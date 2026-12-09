import type {Snapshot} from './api';

/** Count open negotiations from this seat's perspective, with incoming replies first. */
export function agreementAttention({agreements, viewerId}: Snapshot) {
    let reply = 0;
    let pending = 0;
    if (viewerId && agreements?.windowId) {
        for (const offer of agreements.offers) {
            if (offer.windowId !== agreements.windowId || !offer.pendingResponders.length) continue;
            if (offer.pendingResponders.includes(viewerId)) {
                reply++;
            } else if (offer.proposer === viewerId || offer.signatories.includes(viewerId) ||
                (offer.kind === 'PAYOUT' && offer.target === viewerId)) {
                pending++;
            }
        }
    }
    const state = reply ? 'reply' : pending ? 'pending' : null;
    return {state, reply, pending} as const;
}
