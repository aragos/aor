package dev.aragos.aor.ai

import dev.aragos.aor.AgreementCardProspect
import dev.aragos.aor.AgreementKind
import dev.aragos.aor.AgreementOperation
import dev.aragos.aor.BotPlayedCard
import dev.aragos.aor.PayoutSize
import dev.aragos.aor.PlayerId
import dev.aragos.aor.TableAgreementOffer
import dev.aragos.aor.TableAgreementsView

/** One seat's own legal card prospects, public discussion and public plays this phase. */
data class AgreementPosition<Id : Any>(
    val seat: PlayerId,
    val table: TableAgreementsView<Id>,
    val scores: Map<PlayerId, Int>,
    val cards: List<AgreementCardProspect>,
    val played: List<BotPlayedCard>,
    val playing: Boolean,
)

/** Selected public terms. Submission identity and optimistic versions belong to the caller. */
data class AgreementChoice<Id : Any>(
    val operation: AgreementOperation,
    val target: PlayerId? = null,
    val size: PayoutSize? = null,
    val allies: Int? = null,
    val offerId: Id? = null,
)

/** Same deterministic, seat-private policy for browser play and both arms of a training deal. */
object AgreementPolicy {
    fun <Id : Any> negotiate(work: AgreementPosition<Id>): AgreementChoice<Id>? {
        val offers = work.table.offers
        val reserved = offers.any { reservesCard(it, work.seat) }
        // A returned quote may commit our original card before a different invitation claims it.
        val invitation =
            offers.firstOrNull { AgreementOperation.ACCEPT in it.operations }
                ?: offers.firstOrNull {
                    AgreementOperation.COUNTER in it.operations ||
                        AgreementOperation.JOIN in it.operations
                }
        if (invitation != null) {
            val decline =
                AgreementChoice(operation = AgreementOperation.DECLINE, offerId = invitation.id)
            if (reserved) return decline
            if (invitation.kind == AgreementKind.PAYOUT)
                return payoutReply(work, invitation) ?: decline
            if (!invitation.agreed && work.seat !in invitation.pendingResponders) return decline
            val canJoin =
                credibleTarget(work, invitation.target) &&
                    work.cards.any { it.target == invitation.target }
            return if (canJoin) AgreementChoice(AgreementOperation.JOIN, offerId = invitation.id)
            else decline
        }
        if (reserved) return null
        return propose(work)
    }

    /** Follow signatures using only legal prospects and actions strictly after agreement. */
    fun <Id : Any> promisedPlay(work: AgreementPosition<Id>): String? {
        if (!work.playing) return null
        for (offer in work.table.offers) {
            if (!offer.agreed || work.seat !in offer.signatories) continue
            val signedAt = agreedFrom(offer, work.seat) ?: continue
            if (
                work.played.any {
                    it.revision > signedAt && matches(offer, work.seat, it.payouts, it.target)
                }
            )
                continue
            bestMatch(work, offer)?.let {
                return it.command
            }
        }
        return null
    }

    private fun reservesCard(offer: TableAgreementOffer<*>, seat: PlayerId): Boolean {
        if (offer.agreed) return seat in offer.signatories
        if (offer.pendingResponders.isEmpty()) return false
        return when (offer.kind) {
            AgreementKind.PAYOUT -> offer.target == seat && offer.returnSize != null
            AgreementKind.ATTACK -> seat in offer.signatories
        }
    }

    private fun <Id : Any> payoutReply(
        work: AgreementPosition<Id>,
        offer: TableAgreementOffer<Id>,
    ): AgreementChoice<Id>? {
        val proposing = work.seat == offer.proposer
        val partner = if (proposing) offer.target else offer.proposer
        val incoming = (if (proposing) offer.returnSize else offer.size) ?: return null
        val scale = offer.scale ?: return null
        val order = work.table.remainingPlayers
        if (work.seat !in order || partner !in order) return null
        val card = bestMatch(work, offer) ?: return null
        val minimum =
            when (incoming) {
                PayoutSize.LOW -> 1
                PayoutSize.MEDIUM -> scale.mediumFrom
                PayoutSize.HIGH -> scale.highFrom
            }
        // Equal thresholds can leave an advertised band empty for this offer.
        if (scale.sizeOf(minimum) != incoming) return null
        val credit =
            if (order.indexOf(work.seat) < order.indexOf(partner)) minimum * 0.5
            else minimum.toDouble()
        if (relativeGain(card, work.seat) + credit < 0) return null
        if (proposing) return AgreementChoice(AgreementOperation.ACCEPT, offerId = offer.id)
        val size = scale.sizeOf(card.payouts[partner] ?: 0) ?: return null
        return AgreementChoice(AgreementOperation.COUNTER, offerId = offer.id, size = size)
    }

    private fun <Id : Any> propose(work: AgreementPosition<Id>): AgreementChoice<Id>? {
        val table = work.table
        val scale = table.scale ?: return null
        val payout =
            work.cards
                .flatMap { card ->
                    table.payoutTargets.mapNotNull { partner ->
                        val amount = card.payouts[partner] ?: 0
                        val size = scale.sizeOf(amount) ?: return@mapNotNull null
                        val value =
                            relativeGain(card, work.seat) +
                                minOf(amount, card.payouts[work.seat] ?: 0)
                        if (value < 0) null
                        else
                            value to
                                AgreementChoice<Id>(
                                    AgreementOperation.PROPOSE_PAYOUT,
                                    target = partner,
                                    size = size,
                                )
                    }
                }
                .maxByOrNull { it.first }
        if (payout != null) return payout.second
        // Leave the hand available for quotes on other outgoing offers.
        if (
            table.offers.any {
                it.kind == AgreementKind.PAYOUT &&
                    it.proposer == work.seat &&
                    it.target in it.pendingResponders
            }
        )
            return null
        val target =
            table.attackTargets
                .filter { option ->
                    credibleTarget(work, option.target) &&
                        work.cards.any { it.target == option.target }
                }
                .maxByOrNull { work.scores[it.target] ?: Int.MIN_VALUE }
                ?.target ?: return null
        return AgreementChoice(AgreementOperation.PROPOSE_ATTACK, target = target, allies = 1)
    }

    private fun credibleTarget(work: AgreementPosition<*>, target: PlayerId): Boolean {
        val own = work.scores[work.seat] ?: return false
        val rival = work.scores[target] ?: return false
        return rival >= own
    }

    /** Immediate payout relative to the largest rival gain from this same card. */
    private fun relativeGain(card: AgreementCardProspect, seat: PlayerId): Int =
        (card.payouts[seat] ?: 0) - (card.payouts.filterKeys { it != seat }.values.maxOrNull() ?: 0)

    private fun bestMatch(
        work: AgreementPosition<*>,
        offer: TableAgreementOffer<*>,
    ): AgreementCardProspect? =
        work.cards
            .filter { matches(offer, work.seat, it.payouts, it.target) }
            .maxByOrNull { relativeGain(it, work.seat) }

    private fun matches(
        offer: TableAgreementOffer<*>,
        seat: PlayerId,
        payouts: Map<PlayerId, Int>,
        target: PlayerId?,
    ): Boolean {
        if (offer.kind == AgreementKind.ATTACK) return offer.target == target
        val proposing = seat == offer.proposer
        val amount = payouts[if (proposing) offer.target else offer.proposer] ?: 0
        val size = if (proposing) offer.size else offer.returnSize
        // Before quoting a return, and for legacy signed favors, any positive payout qualifies.
        return if (size == null) amount > 0 else offer.scale?.sizeOf(amount) == size
    }

    private fun agreedFrom(offer: TableAgreementOffer<*>, seat: PlayerId): Int? {
        if (offer.kind == AgreementKind.PAYOUT) {
            return offer.responses
                .firstOrNull {
                    it.operation == AgreementOperation.ACCEPT ||
                        it.operation == AgreementOperation.JOIN
                }
                ?.revision
        }
        val joins =
            offer.responses.filter {
                it.operation == AgreementOperation.JOIN && it.player in offer.signatories
            }
        val quorum = joins.getOrNull(offer.allies - 1)?.revision ?: return null
        return maxOf(quorum, joins.firstOrNull { it.player == seat }?.revision ?: offer.revision)
    }
}
