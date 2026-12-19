import type {BotAgreementAction, BotAgreementSeat, BotJob, BotWork} from '../api.ts';

export type BotRunnerStatus = 'starting' | 'waiting' | 'thinking' | 'other' | 'paused' | 'stopped' | 'uncertain' | 'finished';

export interface BotRunnerDependencies {
    runner: (operation: 'claim' | 'renew', epoch: number, signal: AbortSignal) => Promise<BotWork>;
    work: (epoch: number, signal: AbortSignal) => Promise<BotWork>;
    submit: (work: BotWork, job: BotJob, command: string, operationId: string, signal: AbortSignal,
        thinkMillis?: number) => Promise<BotWork>;
    negotiate: (seat: BotAgreementSeat, signal: AbortSignal) => Promise<BotAgreementAction | null>;
    submitAgreement: (work: BotWork, seat: string, action: BotAgreementAction, operationId: string, signal: AbortSignal) => Promise<BotWork>;
    think: (job: BotJob, signal: AbortSignal) => Promise<string>;
    changed: () => Promise<void>;
    suspended: () => boolean;
    status: (value: BotRunnerStatus) => void;
    uuid: () => string;
    now?: () => number;
    /** Monotonic milliseconds for opt-in worker timings, independent of wall-clock lease expiry. */
    playtestClock?: () => number;
}

function failureCode(failure: unknown): string {
    return typeof failure === 'object' && failure !== null && 'code' in failure ? String(failure.code) : 'BOT_POLICY_FAILED';
}

/** One lease and serial decision loop serve every automated seat. Stop fences all local callbacks. */
export function startBotRunner(initialEpoch: number, dependencies: BotRunnerDependencies) {
    const controller = new AbortController();
    const {signal} = controller;
    const now = dependencies.now ?? Date.now;
    let wakeUp: (() => void) | undefined;
    let epoch = initialEpoch;
    let acquired = false;
    let pending: BotWork | undefined;
    let leaseUntil = 0;
    let refreshAfter = 0;
    const status = (value: BotRunnerStatus) => {if (!signal.aborted) dependencies.status(value);};
    function wait(milliseconds: number) {
        return new Promise<void>(resolve => {
            const finish = () => {
                clearTimeout(timer);
                signal.removeEventListener('abort', finish);
                if (wakeUp === finish) wakeUp = undefined;
                resolve();
            };
            const timer = setTimeout(finish, milliseconds);
            wakeUp = finish;
            signal.addEventListener('abort', finish, {once: true});
            if (signal.aborted) finish();
        });
    }
    async function publishChange() {
        if (signal.aborted) return;
        refreshAfter = now() + 1000;
        try {await dependencies.changed();}
        catch { /* The table's regular authorized poll reconciles a missed refresh. */ }
    }
    async function run() {
        status('starting');
        while (!signal.aborted) {
            try {
                if (dependencies.suspended()) {await wait(150); continue;}
                const work = pending ?? (leaseUntil - now() <= 10000
                    ? await dependencies.runner(acquired ? 'renew' : 'claim', epoch, signal)
                    : await dependencies.work(epoch, signal));
                pending = undefined;
                if (signal.aborted) return;
                epoch = work.epoch;
                leaseUntil = work.leaseUntil;
                acquired = true;
                if (work.paused) {
                    status('paused');
                    await publishChange();
                    return;
                }
                const job = work.observations[0];
                const seats = work.agreementSeats ?? [];
                let submit: ((operationId: string) => Promise<BotWork>) | undefined;
                // Give every seat its own private input. Answer invitations before ordinary play.
                for (const seat of seats) {
                    const action = await dependencies.negotiate(seat, signal);
                    if (signal.aborted) return;
                    if (action) {
                        submit = id => dependencies.submitAgreement(work, seat.seat, action, id, signal);
                        break;
                    }
                }
                if (!submit && job) {
                    status('thinking');
                    const agreementSeat = seats.find(seat => seat.seat === job.seat && seat.playing);
                    const clock = dependencies.playtestClock;
                    const started = clock?.();
                    const command = await dependencies.think(agreementSeat ? {...job, agreementSeat} : job, signal);
                    const thinkMillis = clock && started !== undefined
                        ? Math.min(60_000, Math.max(0, Math.round(clock() - started))) : undefined;
                    submit = id => dependencies.submit(work, job, command, id, signal, thinkMillis);
                }
                if (signal.aborted) return;
                if (!submit) {status('waiting'); await wait(2000); continue;}
                // Human mutations can change decisions without advancing the public revision.
                if (dependencies.suspended()) continue;
                const operationId = dependencies.uuid();
                try {
                    pending = await submit(operationId);
                } catch (failure) {
                    if (signal.aborted) return;
                    if (failureCode(failure) !== 'OUTCOME_UNKNOWN') throw failure;
                    const reconciled = await dependencies.work(epoch, signal);
                    if (signal.aborted) return;
                    await publishChange();
                    if (!reconciled.operationReceipts?.includes(operationId)) {
                        status('uncertain');
                        return;
                    }
                    pending = reconciled;
                }
                if (signal.aborted) return;
                // The submit response already carries the next authorized decision.
                // Flush at a human handoff. A paused or finished response flushes above.
                if (!pending.paused && (!pending.observations.length || now() >= refreshAfter)) {
                    await publishChange();
                }
            } catch (failure) {
                if (signal.aborted) return;
                const code = failureCode(failure);
                if (['STALE_REVISION', 'STALE_SUBMISSION', 'STALE_AGREEMENTS', 'BOT_DECISION_CHANGED'].includes(code)) {
                    pending = undefined;
                    continue;
                }
                if (['BOT_RUNNER_BUSY', 'BOT_LEASE_HELD'].includes(code)) {
                    acquired = false;
                    leaseUntil = 0;
                    status('other');
                    await wait(10000);
                    continue;
                }
                if (code === 'BOT_RUNNER_EXPIRED') {
                    acquired = false;
                    leaseUntil = 0;
                    pending = undefined;
                    continue;
                }
                if (code === 'BOT_PAUSED') {
                    status('paused');
                    await publishChange();
                    return;
                }
                status(code === 'OUTCOME_UNKNOWN' ? 'uncertain' : 'stopped');
                await publishChange();
                return;
            }
        }
    }
    const done = run();
    return {
        done,
        wake: () => wakeUp?.(),
        stop: () => controller.abort(),
    };
}
