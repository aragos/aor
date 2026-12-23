package dev.aragos.aor.ai

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.EventId
import dev.aragos.aor.GameState
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PlayerId
import kotlin.test.Test

/** Responses and projections from the frozen strategy evaluator on the same purchase offers. */
class StrategyPurchasesTest {
    private val buyer = PlayerId("p1")

    @Test
    fun threePlayerModelKeepsSmallGainsBelowItsThreshold() {
        val state = purchaseFixture(count = 3, cash = 60)

        val actual = responses(state)

        assertThat(actual)
            .containsExactly(
                "buy-advance B",
                "buy-advance I",
                "buy-advance F",
                "buy-advance I",
                "buy-advance R",
                "buy-advance I",
                "buy-advance W",
                "buy-advance I",
            )
    }

    @Test
    fun fourPlayerModelPrefersHolyIndulgenceToPassing() {
        val state = purchaseFixture(count = 4, cash = 60)

        val actual = responses(state)

        assertThat(actual).containsEntry("pass", "buy-advance F")
    }

    @Test
    fun immediatelyFatalHolyIndulgenceCannotReplacePassing() {
        val state = purchaseFixture(count = 4, cash = 60, misery = MiseryStep.THOUSAND)

        val actual = responses(state)

        assertThat(actual).containsEntry("pass", "buy-advance I")
    }

    @Test
    fun fivePlayerModelPrefersCaravanToWrittenRecord() {
        val state = purchaseFixture(count = 5, cash = 35)

        val actual = responses(state)

        assertThat(actual).containsEntry("buy-advance N", "buy-advance I")
    }

    @Test
    fun sixPlayerModelChoosesSeaworthyVesselsOverHolyIndulgence() {
        val state = purchaseFixture(count = 6, cash = 90)

        val actual = responses(state)

        assertThat(actual).containsEntry("buy-advance F", "buy-advance S")
    }

    @Test
    fun sixPlayerIndulgenceForecastIncludesFiveRivalsAndFutureRounds() {
        val state = purchaseFixture(count = 6, cash = 170)

        val option = options(state).single { it.command == "buy-advance F" }

        assertThat(option.features).containsEntry("economy.indulgenceFuture", 58.33333333333333)
    }

    @Test
    fun publiclyPlayedEventsCannotContributeToExposure() {
        val state =
            purchaseFixture(count = 3, cash = 60)
                .copy(
                    publiclyDiscardedCards =
                        setOf(EventId.FAMINE.cardId, EventId.MYSTICISM_ABOUNDS.cardId)
                )

        val option = options(state).single { it.command == "pass" }

        assertThat(option.features).containsEntry("survival.eventSpaces", 0.0)
    }

    private fun responses(state: GameState) =
        StrategyPolicy.responses(
            BotObservations.from(state, buyer),
            state.viewForDecision(buyer),
            state.publiclyDiscardedCards,
        )

    private fun options(state: GameState) =
        strategyPurchases(
            BotObservations.from(state, buyer),
            state.viewForDecision(buyer),
            state.publiclyDiscardedCards,
        )
}
