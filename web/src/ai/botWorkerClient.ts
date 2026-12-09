import type {BotAgreementAction} from './agreementPolicy';
import type {BotAgreementSeat, BotJob} from '../api';

/** The single worker is terminated on cancellation, so obsolete synchronous searches cannot linger. */
export function createBotWorkerClient() {
    let worker: Worker | undefined;
    let rejectPending: ((reason: Error) => void) | undefined;
    function stop() {
        worker?.terminate();
        worker = undefined;
        rejectPending?.(new Error('Automated decision canceled.'));
        rejectPending = undefined;
    }
    type Reply = {id: string; command?: string; action?: BotAgreementAction | null; error?: string};
    function send<T>(payload: object, signal: AbortSignal, read: (result: Reply) => T | undefined): Promise<T> {
        if (signal.aborted) return Promise.reject(new Error('Automated decision canceled.'));
        if (rejectPending) return Promise.reject(new Error('Only one automated decision can run at a time.'));
        worker ??= new Worker(new URL('./botWorker.ts', import.meta.url), {type: 'module'});
        const current = worker;
        return new Promise<T>((resolve, reject) => {
            const id = crypto.randomUUID();
            const clean = () => {
                clearTimeout(timer);
                signal.removeEventListener('abort', cancel);
                current.removeEventListener('message', message);
                current.removeEventListener('error', failed);
                rejectPending = undefined;
            };
            const fail = () => {clean(); stop(); reject(new Error('Automated policy failed.'));};
            const cancel = () => {clean(); stop(); reject(new Error('Automated decision canceled.'));};
            const failed = () => fail();
            const message = (event: MessageEvent<Reply>) => {
                if (event.data.id !== id) return;
                const result = read(event.data);
                if (event.data.error || result === undefined) {fail(); return;}
                clean(); resolve(result);
            };
            const timer = setTimeout(fail, 10000);
            rejectPending = reason => {clean(); reject(reason);};
            current.addEventListener('message', message);
            current.addEventListener('error', failed);
            signal.addEventListener('abort', cancel, {once: true});
            current.postMessage({id, ...payload});
        });
    }
    function think(job: BotJob, signal: AbortSignal): Promise<string> {
        const {observation, difficulty, seed, policyVersion, initiative, finish, agreementSeat} = job;
        const input = {observation, difficulty, seed, policyVersion, initiative, finish};
        return send(agreementSeat ? {...input, agreementSeat} : input, signal,
            reply => reply.command ? job.commandResponses?.[reply.command] ?? reply.command : undefined);
    }
    function negotiate(seat: BotAgreementSeat, signal: AbortSignal): Promise<BotAgreementAction | null> {
        return send({negotiate: seat}, signal, reply => reply.action);
    }
    return {think, negotiate, stop};
}
