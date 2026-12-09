package dev.aragos.aor.training

import dev.aragos.aor.AppliedLeaderDiscount
import dev.aragos.aor.GameView
import dev.aragos.aor.PatronageOfferView
import dev.aragos.aor.ViolationCode
import dev.aragos.aor.ai.BotObservation

/** Tests a conservative paid-claim guard using only current authorized purchase information. */
internal object FeedbackPatronageGuard {
    fun filter(observation: BotObservation, view: GameView): BotObservation {
        val rejected =
            view.patronageOffers
                .filter { offer ->
                    offer.cost > 0 && !affordsNetDiscount(view, offer)
                }
                .map(PatronageOfferView::command)
                .toSet()
        return if (rejected.isEmpty()) observation
        else
            observation.copy(
                candidates = observation.candidates.filterNot { it.command in rejected }
            )
    }

    private fun affordsNetDiscount(view: GameView, offer: PatronageOfferView): Boolean {
        val leader =
            view.playedLeaderDiscounts.single { "patronize ${it.leader.cardId}" == offer.command }
        val discounts = leader.discounts.associateBy { it.advance }
        return view.advanceOffers.any { advance ->
            val reason = advance.unavailableReason
            if (reason != null && reason != ViolationCode.INSUFFICIENT_CASH.name) return@any false
            val quote = advance.priceBreakdown ?: return@any false
            val credit = discounts[advance.advance] ?: return@any false
            if (credit.conditionalAmount <= 0) return@any false
            val after =
                quote
                    .copy(
                        leaders =
                            quote.leaders +
                                AppliedLeaderDiscount(
                                    leader.leader.cardId,
                                    credit.conditionalAmount,
                                    credit.writtenRecordBonus,
                                )
                    )
                    .price
            after <= offer.payerCashAfter && quote.price - after > offer.cost
        }
    }
}
