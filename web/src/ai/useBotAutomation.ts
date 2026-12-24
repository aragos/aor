import {useEffect, useRef, useState} from 'react';
import {request} from '../api';
import type {BotWork, Snapshot} from '../api';
import {startBotRunner} from './botRunner';
import type {BotRunnerStatus} from './botRunner';
import {createBotWorkerClient} from './botWorkerClient';

export function useBotAutomation(snapshot: Snapshot | null, token: string | undefined,
    humanBusy: {current: boolean}, changed: () => Promise<void>) {
    const [status, setStatus] = useState<BotRunnerStatus>('starting');
    const [review, setReview] = useState<{epoch: number; version: number}>();
    const released = useRef<{gameId: string; windowId: string; offers: Set<string>} | null>(null);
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
    const windowId = snapshot?.agreements?.windowId;
    const agreementVersion = snapshot?.agreementVersion;
    const canNegotiate = !!automation?.pausedAfterPhase && !!windowId;
    const epoch = automation?.epoch ?? 0;
    const blocked = blockedEpoch === epoch;
    const ended = snapshot?.game.stage === 'FINISHED' || (snapshot?.status !== undefined && snapshot.status !== 'ACTIVE');
    const viewer = snapshot?.viewerId;

    useEffect(() => {
        if (!gameId || !canControl || (paused && !canNegotiate) || ended || operating || blocked) return;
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
            releasedOffers: id => released.current?.gameId === gameId && released.current.windowId === id
                ? released.current.offers : undefined,
            autoDeclineSeat: () => current.current.snapshot?.agreements?.alwaysDecline ? viewer ?? null : null,
            status: (value, version) => {
                // A first claim can refresh the table into a new epoch before this effect restarts.
                // Only the runner attached to that snapshot may present its continue button.
                if (value === 'negotiating' && version !== undefined) {
                    setReview(previous => previous?.epoch === epoch && previous.version === version
                        ? previous : {epoch, version});
                }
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
    }, [gameId, viewer, token, canControl, paused, canNegotiate, epoch, ended, operating, blocked, humanBusy, playtesting]);

    useEffect(() => {active.current?.wake();}, [snapshot?.revision, snapshot?.game.activity?.decisionEntry,
        snapshot?.submissionVersion, agreementVersion, snapshot?.agreements?.alwaysDecline]);
    useEffect(() => () => {
        controls.current?.abort();
        phasePauseRequest.current?.abort();
    }, [gameId, viewer, token]);

    const reviewingCards = canControl && !paused && status === 'negotiating'
        && review?.epoch === epoch && !!windowId;
    const readyToPlay = reviewingCards && review.version === agreementVersion && !operating;
    function continueCards() {
        if (!readyToPlay || !gameId || !windowId || !snapshot?.agreements || humanBusy.current) return;
        const pending = snapshot.agreements.offers.filter(offer =>
            offer.windowId === windowId && offer.pendingResponders.length);
        released.current = {gameId, windowId, offers: new Set(pending.map(offer => offer.id))};
        setStatus('thinking');
        active.current?.wake();
    }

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
        reviewingCards, readyToPlay, continueCards, operating, control, savingPhasePause, phasePauseError, setPhasePause,
    };
}
