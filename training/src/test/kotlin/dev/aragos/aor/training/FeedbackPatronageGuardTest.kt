package dev.aragos.aor.training

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.GameState
import dev.aragos.aor.PlayerId
import dev.aragos.aor.RuleOptions
import dev.aragos.aor.ai.BotObservations
import kotlin.test.Test

class FeedbackPatronageGuardTest {
    @Test
    fun keepsPaidClaimWithAnAffordableNetDiscount() {
        val (state, buyer) = paidClaim()
        val view = state.viewForDecision(buyer)
        val offer = view.patronageOffers.single { it.cost > 0 }

        val choices = FeedbackPatronageGuard.filter(BotObservations.from(state, buyer), view)

        assertThat(choices.candidates.map { it.command }).contains(offer.command)
    }

    @Test
    fun skipsPayableClaimWhenBuyerCannotAffordADiscountedAdvance() {
        val (state, buyer) = paidClaim()
        val offer = state.viewForDecision(buyer).patronageOffers.single { it.cost > 0 }
        val constrained =
            state.copy(
                players =
                    state.players + (buyer to state.playerState(buyer).copy(cash = offer.cost))
            )
        val view = constrained.viewForDecision(buyer)
        assertThat(view.patronageOffers.map { it.command }).contains(offer.command)

        val choices = FeedbackPatronageGuard.filter(BotObservations.from(constrained, buyer), view)

        assertThat(choices.candidates.map { it.command }).doesNotContain(offer.command)
    }

    private fun paidClaim(): Pair<GameState, PlayerId> {
        val state =
            BotDecisionCurriculum.positions(4, RuleOptions.AH1996).first { position ->
                val actor = position.flow.actor ?: return@first false
                position.viewForDecision(actor).patronageOffers.any { it.cost > 0 }
            }
        return state to
            checkNotNull(state.flow.actor) { "The paid claim requires a current buyer." }
    }
}
