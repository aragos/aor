import type {AgreementOfferView, AgreementRequest, BotAgreementSeat, BotCardProspect, PayoutScale, PayoutSize} from '../api.ts';

export type BotAgreementAction = Exclude<AgreementRequest, {operation: 'PREFERENCE'}>;
type CardEffect = Pick<BotCardProspect, 'payouts' | 'target'>;

function sizeOf(amount: number, scale: PayoutScale): PayoutSize | null {
    if (amount <= 0) return null;
    if (amount >= scale.highFrom) return 'HIGH';
    return amount >= scale.mediumFrom ? 'MEDIUM' : 'LOW';
}

function matches(effect: CardEffect, offer: AgreementOfferView, seat: string): boolean {
    if (offer.kind === 'ATTACK') return effect.target === offer.target;
    const proposing = seat === offer.proposer;
    const amount = effect.payouts[proposing ? offer.target : offer.proposer] ?? 0;
    const promised = proposing ? offer.size : offer.returnSize;
    // An initial reply and legacy reciprocal favors can use any positive payout.
    if (!promised) return amount > 0;
    return !!offer.scale && sizeOf(amount, offer.scale) === promised;
}

/** Conservative one-card return relative to the largest opposing gain from the same play. */
function relativeGain(card: CardEffect, seat: string) {
    const rival = Math.max(0, ...Object.entries(card.payouts)
        .filter(([player]) => player !== seat).map(([, gain]) => gain));
    return (card.payouts[seat] ?? 0) - rival;
}

function bestMatch(work: BotAgreementSeat, offer: AgreementOfferView) {
    return work.cards.filter(card => matches(card, offer, work.seat))
        .sort((a, b) => relativeGain(b, work.seat) - relativeGain(a, work.seat))[0];
}

function reservesCard(offer: AgreementOfferView, work: BotAgreementSeat): boolean {
    if (offer.agreed) return offer.signatories.includes(work.seat);
    if (!offer.pendingResponders.length) return false;
    return offer.kind === 'PAYOUT' ? offer.target === work.seat && !!offer.returnSize
        : offer.signatories.includes(work.seat);
}

function payoutReply(work: BotAgreementSeat, offer: AgreementOfferView): BotAgreementAction {
    const decline = {operation: 'DECLINE', offerId: offer.id} as const;
    const proposing = work.seat === offer.proposer;
    const partner = proposing ? offer.target : offer.proposer;
    const incoming = proposing ? offer.returnSize : offer.size;
    const order = work.table.remainingPlayers;
    if (!incoming || !offer.scale || !order.includes(partner) || !order.includes(work.seat)) return decline;
    const card = bestMatch(work, offer);
    if (!card) return decline;
    const minimumReturn = incoming === 'HIGH' ? offer.scale.highFrom : incoming === 'MEDIUM' ? offer.scale.mediumFrom : 1;
    // A partner who plays later may never reciprocate. Discount that uncertain return before signing.
    const firstMover = order.indexOf(work.seat) < order.indexOf(partner);
    if (relativeGain(card, work.seat) + minimumReturn * (firstMover ? 0.5 : 1) < 0) return decline;
    if (proposing) return {operation: 'ACCEPT', offerId: offer.id};
    const size = sizeOf(card.payouts[partner], offer.scale);
    return size ? {operation: 'COUNTER', offerId: offer.id, size} : decline;
}

/** Inspect only this bot's prospects and the public terms when deciding whether to volunteer. */
export function negotiate(work: BotAgreementSeat): BotAgreementAction | null {
    const offers = work.table.offers;
    const commitment = offers.some(offer => reservesCard(offer, work));
    const invitation = offers.find(offer => offer.operations.includes('ACCEPT')) ??
        offers.find(offer => offer.operations.includes('COUNTER') || offer.operations.includes('JOIN'));
    if (invitation) {
        if (commitment) return {operation: 'DECLINE', offerId: invitation.id};
        if (invitation.kind === 'PAYOUT') return payoutReply(work, invitation);
        const accept = !!bestMatch(work, invitation) && work.scores[invitation.target] >= work.scores[work.seat];
        return {operation: accept ? 'JOIN' : 'DECLINE', offerId: invitation.id};
    }
    if (commitment || !work.table.scale) return null;
    const scale = work.table.scale;
    const payouts = work.cards.flatMap(card => work.table.payoutTargets.flatMap(target => {
        const amount = card.payouts[target] ?? 0;
        const size = sizeOf(amount, scale);
        // Prefer mutually beneficial trades and avoid handing the largest windfall to a bystander.
        const value = relativeGain(card, work.seat) + Math.min(amount, card.payouts[work.seat] ?? 0);
        return size && value >= 0 ? [{target, size, value}] : [];
    })).sort((a, b) => b.value - a.value);
    const payout = payouts[0];
    if (payout) return {operation: 'PROPOSE_PAYOUT', target: payout.target, size: payout.size};
    // An outgoing payout request leaves room for other offers until someone quotes a return.
    // Keep that opportunity open before volunteering for a conditional attack.
    if (offers.some(offer => offer.kind === 'PAYOUT' && offer.proposer === work.seat &&
        offer.pendingResponders.includes(offer.target))) return null;
    const target = work.table.attackTargets.filter(({target}) =>
        work.cards.some(card => card.target === target) && work.scores[target] >= work.scores[work.seat])
        .sort((a, b) => work.scores[b.target] - work.scores[a.target])[0];
    return target ? {operation: 'PROPOSE_ATTACK', target: target.target, allies: 1} : null;
}

/** Ignore card plays from before the coalition reached quorum or the seat itself signed. */
function agreedFrom(offer: AgreementOfferView, seat: string): number | undefined {
    if (offer.kind === 'PAYOUT') {
        // Existing accepted one-step favors have a JOIN in place of the proposer's ACCEPT.
        return offer.responses.find(reply => reply.operation === 'ACCEPT' || reply.operation === 'JOIN')?.revision;
    }
    // Signatures can be withdrawn only before quorum. The remaining joins are in posting order.
    const joins = offer.responses.filter(reply => reply.operation === 'JOIN' && offer.signatories.includes(reply.player));
    const quorumAt = joins[offer.allies - 1]?.revision;
    if (quorumAt === undefined) return undefined;
    const joinedAt = joins.find(reply => reply.player === seat)?.revision ?? offer.revision;
    return Math.max(joinedAt, quorumAt);
}

/** Follow an agreed plan whenever legally possible, using the seat's public plays on reload. */
export function promisedPlay(work: BotAgreementSeat): string | null {
    if (!work.playing) return null;
    for (const offer of work.table.offers) {
        if (!offer.agreed || !offer.signatories.includes(work.seat)) continue;
        const agreedAt = agreedFrom(offer, work.seat);
        if (agreedAt === undefined || work.played.some(play =>
            play.revision > agreedAt && matches(play, offer, work.seat))) continue;
        const card = bestMatch(work, offer);
        if (card) return card.command;
    }
    return null;
}
