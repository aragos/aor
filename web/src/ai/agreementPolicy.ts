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
    if (seat !== offer.proposer) return (effect.payouts[offer.proposer] ?? 0) > 0;
    return !!offer.scale && sizeOf(effect.payouts[offer.target] ?? 0, offer.scale) === offer.size;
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

function pendingOrAgreed(offer: AgreementOfferView, work: BotAgreementSeat): boolean {
    if (offer.agreed) return true;
    const available = work.table.remainingPlayers.filter(player => player !== offer.proposer &&
        (offer.kind === 'PAYOUT' ? player === offer.target : player !== offer.target) &&
        !offer.responses.some(response => response.player === player));
    return offer.signatories.length - 1 + available.length >= offer.allies;
}

function signature(work: BotAgreementSeat) {
    return work.table.offers.find(offer => offer.signatories.includes(work.seat) && pendingOrAgreed(offer, work));
}

/** Inspect only this bot's prospects and the public terms when deciding whether to volunteer. */
export function negotiate(work: BotAgreementSeat): BotAgreementAction | null {
    const commitment = signature(work);
    const invitation = work.table.offers.find(offer => offer.operations.includes('JOIN'));
    if (invitation) {
        const card = bestMatch(work, invitation);
        let accept = !commitment && !!card;
        if (accept && card && invitation.kind === 'PAYOUT' && invitation.scale) {
            const {mediumFrom, highFrom} = invitation.scale;
            const expected = invitation.size === 'HIGH' ? highFrom :
                invitation.size === 'MEDIUM' ? mediumFrom : 1;
            // A later partner may never reciprocate. Discount that uncertain return before signing.
            const firstMover = work.table.remainingPlayers.indexOf(work.seat) <
                work.table.remainingPlayers.indexOf(invitation.proposer);
            accept = relativeGain(card, work.seat) + expected * (firstMover ? 0.5 : 1) >= 0;
        } else if (accept && invitation.kind === 'ATTACK') {
            accept = work.scores[invitation.target] >= work.scores[work.seat];
        }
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
    const target = work.table.attackTargets.filter(({target}) =>
        work.cards.some(card => card.target === target) && work.scores[target] >= work.scores[work.seat])
        .sort((a, b) => work.scores[b.target] - work.scores[a.target])[0];
    return target ? {operation: 'PROPOSE_ATTACK', target: target.target, allies: 1} : null;
}

/** Ignore card plays from before the coalition reached quorum or the seat itself signed. */
function agreedFrom(offer: AgreementOfferView, seat: string): number | undefined {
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
    const offer = signature(work);
    if (!offer?.agreed) return null;
    const agreedAt = agreedFrom(offer, work.seat);
    if (agreedAt === undefined || work.played.some(play =>
        play.revision > agreedAt && matches(play, offer, work.seat))) return null;
    return bestMatch(work, offer)?.command ?? null;
}
