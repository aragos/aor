package dev.aragos.aor.ai

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.BoardState
import dev.aragos.aor.GameHeader
import dev.aragos.aor.GameState
import dev.aragos.aor.Player
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PlayerState
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.PurchaseStep
import dev.aragos.aor.Stage
import dev.aragos.aor.TurnFlow
import dev.aragos.aor.TurnOrderSelection
import kotlin.test.Test

/** Expected gains and commands from the December 18 study's frozen JVM evaluator. */
class QualifiedPurchasePolicyTest {
    private val buyer = PlayerId("p1")

    @Test
    fun threeSeatForecastValuesNewSeaworthyRoutes() {
        val state = fixture(count = 3, cash = 170)

        val gain = gainOverPass(state, AdvanceId.SEAWORTHY_VESSELS)

        assertThat(gain).isEqualTo(0.07397341365446512)
    }

    @Test
    fun fourSeatForecastValuesResearchSavingsOnTheNextPurchase() {
        val state = fixture(count = 4, cash = 170)

        val gain = gainOverPass(state, AdvanceId.INSTITUTIONAL_RESEARCH)

        assertThat(gain).isEqualTo(0.024182951051470326)
    }

    @Test
    fun threeSeatPurchaseReplacesOverlandEastWithNationalism() {
        val state = fixture(count = 3, cash = 60)

        val responses = responses(state)

        assertThat(responses).containsEntry("buy-advance R", "buy-advance W")
    }

    @Test
    fun fourSeatPurchaseReplacesHolyIndulgenceWithSeaworthyVessels() {
        val state = fixture(count = 4, cash = 90)

        val responses = responses(state)

        assertThat(responses).containsEntry("buy-advance F", "buy-advance S")
    }

    @Test
    fun passCanReplaceAnAffordableAdvance() {
        val state = fixture(count = 3, cash = 35)

        val responses = responses(state)

        assertThat(responses).containsEntry("buy-advance E", "pass")
    }

    @Test
    fun bestIncumbentChoiceStaysWithHard() {
        val state = fixture(count = 3, cash = 170)

        val responses = responses(state)

        assertThat(responses).doesNotContainKey("buy-advance S")
    }

    @Test
    fun patronageIsNeitherReplacedNorProposed() {
        val state = fixture(count = 4, cash = 170)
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

    private fun fixture(count: Int, cash: Int): GameState {
        val capitals = listOf("venice", "genoa", "barcelona", "paris").take(count)
        val seats = capitals.indices.map { PlayerId("p${it + 1}") }
        val players = seats.map { Player(it, it.value) }
        val board =
            seats.zip(capitals).fold(BoardState()) { current, (id, capital) ->
                current.placeMarker(ProvinceId(capital), id).board
            }
        return GameState(
            header = GameHeader(players, buyer),
            stage = Stage.PURCHASE,
            turnNumber = 2,
            turnOrderSelection = TurnOrderSelection(seats),
            players =
                players.zip(capitals).associate { (player, capital) ->
                    player.id to
                        PlayerState(
                            player = player,
                            capital = capital,
                            cash = cash,
                            poolTokens = 10,
                            stockTokens = 26,
                        )
                },
            board = board,
            flow =
                TurnFlow(
                    actor = buyer,
                    phaseStarted = true,
                    phaseBookkeepingApplied = true,
                    purchaseStep = PurchaseStep.ADVANCES,
                ),
        )
    }
}
