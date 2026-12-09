package dev.aragos.aor.training

import dev.aragos.aor.AdvanceId
import dev.aragos.aor.GameState
import dev.aragos.aor.PlayerId

/** Cash saved on quoted advance purchases and protection money paid through Patronage. */
internal class LeaderEconomyTrace {
    data class Summary(
        val ownLeaderSavings: Int,
        val patronageSavings: Int,
        val protectionPaid: Int,
    )

    private var ownLeaderSavings = 0
    private var patronageSavings = 0
    private var protectionPaid = 0

    fun observe(state: GameState, actor: PlayerId, command: String) {
        when {
            command.startsWith("patronize ") -> {
                val cardId = command.substringAfter(' ')
                val leader =
                    checkNotNull(state.effects.leaders.firstOrNull { it.leader.cardId == cardId }) {
                        "A recorded Patronage claim requires its played leader."
                    }
                protectionPaid += leader.protectionCash
            }
            command.startsWith("buy-advance ") ->
                recordAdvance(state, actor, AdvanceId.fromLetter(command.last()))
        }
    }

    private fun recordAdvance(state: GameState, actor: PlayerId, advance: AdvanceId) {
        val leaders = state.effects.leaders
        if (leaders.none { it.owner == actor || actor in it.patronageClaimants }) return
        val quote =
            checkNotNull(
                state
                    .viewForDecision(actor)
                    .advanceOffers
                    .firstOrNull { offer -> offer.advance == advance }
                    ?.priceBreakdown
            ) {
                "A recorded advance purchase requires its authoritative price quote."
            }
        if (quote.leaders.isEmpty()) return
        val ownLeaders =
            leaders.filter { leader -> leader.owner == actor }.map { it.leader.cardId }.toSet()
        val ownQuote = quote.copy(leaders = quote.leaders.filter { it.leaderCardId in ownLeaders })
        ownLeaderSavings += quote.copy(leaders = emptyList()).price - ownQuote.price
        patronageSavings += ownQuote.price - quote.price
    }

    fun summary(): Summary = Summary(ownLeaderSavings, patronageSavings, protectionPaid)
}
