import {useEffect, useRef, useState} from 'react';
import {request} from '../api';
import type {BotWork, Snapshot} from '../api';
import {startBotRunner} from './botRunner';
import type {BotRunnerStatus} from './botRunner';
import {createBotWorkerClient} from './botWorkerClient';

export function useBotAutomation(snapshot: Snapshot | null, token: string | undefined,
    humanBusy: {current: boolean}, changed: () => Promise<void>) {
    const [status, setStatus] = useState<BotRunnerStatus>('starting');
    const [operating, setOperating] = useState(false);
    const [blockedEpoch, setBlockedEpoch] = useState<number | null>(null);
    const [phasePauseError, setPhasePauseError] = useState(false);
    const [savingPhasePause, setSavingPhasePause] = useState(false);
    const phasePauseRequest = useRef<AbortController | null>(null);
    const runnerId = useRef(crypto.randomUUID());
    const current = useRef({snapshot, changed});
    current.current = {snapshot, changed};
    const active = useRef<ReturnType<typeof startBotRunner> | null>(null);
    const controls = useRef<AbortController | null>(null);
    const gameId = snapshot?.gameId;
    const playtesting = Boolean(snapshot?.playtest);
    const automation = snapshot?.automation;
    const canControl = automation?.canControl ?? false;
    const paused = automation?.paused ?? false;
    const epoch = automation?.epoch ?? 0;
    const blocked = blockedEpoch === epoch;
    const ended = snapshot?.game.stage === 'FINISHED' || (snapshot?.status !== undefined && snapshot.status !== 'ACTIVE');
    const viewer = snapshot?.viewerId;

    useEffect(() => {
        if (!gameId || !canControl || paused || ended || operating || blocked) return;
        const path = `/api/games/${gameId}/bots`;
        const worker = createBotWorkerClient();
        const running = startBotRunner(epoch, {
            runner: (operation, expectedEpoch, signal) => request<BotWork>(`${path}/runner`, token,
                {operation, runnerId: runnerId.current, expectedEpoch}, signal),
            work: (expectedEpoch, signal) => request<BotWork>(`${path}/work?runnerId=${runnerId.current}&epoch=${expectedEpoch}`, token, undefined, signal),
            playtestClock: playtesting ? () => performance.now() : undefined,
            submit: (work, job, command, operationId, signal, thinkMillis) => request<BotWork>(`${path}/commands`, token, {
                expectedRevision: work.revision, expectedSubmissionVersion: job.submissionVersion,
                epoch: work.epoch, runnerId: runnerId.current, operationId,
                seat: job.seat, decisionId: job.decisionId, command,
                ...(thinkMillis === undefined ? {} : {thinkMillis}),
            }, signal),
            submitAgreement: (work, seat, action, operationId, signal) => request<BotWork>(`${path}/agreements`, token, {
                ...action, expectedRevision: work.revision, expectedAgreementVersion: work.agreementVersion,
                epoch: work.epoch, runnerId: runnerId.current, operationId, seat,
            }, signal),
            negotiate: worker.negotiate,
            think: worker.think,
            changed: () => current.current.changed(),
            suspended: () => humanBusy.current,
            status: value => {
                setStatus(value);
                if (value === 'stopped' || value === 'uncertain') setBlockedEpoch(epoch);
            },
            uuid: () => crypto.randomUUID(),
        });
        active.current = running;
        return () => {
            running.stop(); worker.stop();
            if (active.current === running) active.current = null;
        };
    }, [gameId, viewer, token, canControl, paused, epoch, ended, operating, blocked, humanBusy, playtesting]);

    useEffect(() => {active.current?.wake();}, [snapshot?.revision, snapshot?.game.activity?.decisionEntry, snapshot?.submissionVersion]);
    useEffect(() => () => {
        controls.current?.abort();
        phasePauseRequest.current?.abort();
    }, [gameId, viewer, token]);

    async function control(operation: 'pause' | 'resume') {
        const live = current.current.snapshot;
        if (!live?.automation?.canControl || operating || phasePauseRequest.current) return;
        active.current?.stop();
        setOperating(true);
        const controller = new AbortController();
        controls.current?.abort(); controls.current = controller;
        try {
            await request<BotWork>(`/api/games/${live.gameId}/bots/runner`, token, {
                operation, runnerId: runnerId.current, expectedEpoch: live.automation.epoch,
            }, controller.signal);
            if (controller.signal.aborted) return;
            await current.current.changed();
            if (controller.signal.aborted) return;
            setBlockedEpoch(null);
            setStatus(operation === 'pause' ? 'paused' : 'starting');
        } catch {
            if (!controller.signal.aborted) {setBlockedEpoch(live.automation.epoch); setStatus('uncertain');}
        } finally {
            if (!controller.signal.aborted) setOperating(false);
            if (controls.current === controller) controls.current = null;
        }
    }
    async function setPhasePause(enabled: boolean) {
        const live = current.current.snapshot;
        if (!live?.automation?.canControl || operating || phasePauseRequest.current) return;
        const controller = new AbortController();
        phasePauseRequest.current = controller;
        setSavingPhasePause(true);
        setPhasePauseError(false);
        try {
            await request<BotWork>(`/api/games/${live.gameId}/bots/runner`, token, {
                operation: 'set-phase-pause', runnerId: runnerId.current,
                expectedEpoch: live.automation.epoch, pauseAfterPhase: enabled,
            }, controller.signal);
        } catch {
            if (!controller.signal.aborted) setPhasePauseError(true);
        } finally {
            if (!controller.signal.aborted) {
                try {await current.current.changed();}
                catch { /* The regular game poll refreshes the setting. */ }
            }
            if (phasePauseRequest.current === controller) phasePauseRequest.current = null;
            if (!controller.signal.aborted) setSavingPhasePause(false);
        }
    }

    return {
        status: ended ? 'finished' as const : paused ? 'paused' as const : status,
        operating, control, savingPhasePause, phasePauseError, setPhasePause,
    };
}
