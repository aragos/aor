import {request} from './api';

export interface FeedbackSubmission {
    operationId: string;
    revision: number;
    message: string;
    /** Base64 PNG containing only the selected pixels. */
    imagePng?: string;
}

export type SendPlayerFeedback = (submission: FeedbackSubmission, signal: AbortSignal) => Promise<void>;

export async function sendPlayerFeedback(gamePath: string, token: string | undefined,
    submission: FeedbackSubmission, signal: AbortSignal) {
    await request<{id: string}>(`${gamePath}/feedback`, token, submission, signal);
}
