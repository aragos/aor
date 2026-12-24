package dev.aragos.aor.ai

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.GameState
import dev.aragos.aor.PlayerId
import kotlin.test.Test

/** Expected gains and commands from the December 18 study's frozen JVM evaluator. */
class QualifiedPurchasePolicyTest {
    private val buyer = PlayerId("p1")

    @Test
    fun threeSeatForecastValuesNewSeaworthyRoutes() {
        val state = purchaseFixture(count = 3, cash = 170)

        val gain = gainOverPass(state, AdvanceId.SEAWORTHY_VESSELS)

        assertThat(gain).isEqualTo(0.07397341365446512)
    }

    @Test
    fun fourSeatForecastValuesResearchSavingsOnTheNextPurchase() {
        val state = purchaseFixture(count = 4, cash = 170)

        val gain = gainOverPass(state, AdvanceId.INSTITUTIONAL_RESEARCH)

        assertThat(gain).isEqualTo(0.024182951051470326)
    }

    @Test
    fun threeSeatPurchaseReplacesOverlandEastWithNationalism() {
        val state = purchaseFixture(count = 3, cash = 60)

        val responses = responses(state)

        assertThat(responses).containsEntry("buy-advance R", "buy-advance W")
    }

    @Test
    fun fourSeatPurchaseReplacesHolyIndulgenceWithSeaworthyVessels() {
        val state = purchaseFixture(count = 4, cash = 90)

        val responses = responses(state)

        assertThat(responses).containsEntry("buy-advance F", "buy-advance S")
    }

    @Test
    fun passCanReplaceAnAffordableAdvance() {
        val state = purchaseFixture(count = 3, cash = 35)

        val responses = responses(state)

        assertThat(responses).containsEntry("buy-advance E", "pass")
    }

    @Test
    fun bestIncumbentChoiceStaysWithHard() {
        val state = purchaseFixture(count = 3, cash = 170)

        val responses = responses(state)

        assertThat(responses).doesNotContainKey("buy-advance S")
    }

    @Test
    fun patronageIsNeitherReplacedNorProposed() {
        val state = purchaseFixture(count = 4, cash = 170)
        val observation = BotObservations.from(state, buyer)
        val withPatronage =
            observation.copy(
                candidates = observation.candidates + BotCandidate("patronize leonardo", emptyMap())
            )

        val actual = QualifiedPurchasePolicy.responses(withPatronage, state.viewForDecision(buyer))

        assertThat(actual).isEqualTo(responses(state))
    }

    private fun responses(state: GameState): Map<String, String> =
        QualifiedPurchasePolicy.responses(
            BotObservations.from(state, buyer),
            state.viewForDecision(buyer),
        )

    private fun gainOverPass(state: GameState, advance: AdvanceId): Double {
        val observation = BotObservations.from(state, buyer)
        val comparison = PurchaseComparison(observation, state.viewForDecision(buyer))
        val buy = observation.candidates.single { it.command == "buy-advance ${advance.letter}" }
        val pass = observation.candidates.single { it.command == "pass" }
        return comparison.features(buy).gainOver(comparison.features(pass))
    }
}
