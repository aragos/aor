package dev.aragos.aor.ai

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.CardData
import dev.aragos.aor.Epoch
import dev.aragos.aor.GameState
import dev.aragos.aor.HandCard
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.Stage
import dev.aragos.aor.TurnFlow
import kotlin.test.Test

/** Expected commands and projections obtained from the frozen Java campaign on these offers. */
class StrategyMarketsTest {
    private val actor = PlayerId("p1")
    private val cloth = "play held-cloth-wine commodity cloth"
    private val timber = "play held-timber commodity timber"

    @Test
    fun threeSeatBidCountsPurchasesLostAfterSettingAsideStabilization() {
        val state = fixture(Stage.TOKEN_PURCHASE)

        val option =
            strategyBids(BotObservations.from(state, actor), state.viewForDecision(actor)).single {
                it.command == "buy-tokens 4"
            }

        assertThat(option.features).containsEntry("lostPurchases", 2.0)
    }

    @Test
    fun fourSeatEndgameValuesEarlierOrderOverBuyingTokens() {
        val state =
            fixture(Stage.TOKEN_PURCHASE, count = 4, cash = 60).copy(currentEpoch = Epoch.THREE)

        val actual = responses(state)

        assertThat(actual).containsEntry("buy-tokens 14", "buy-tokens 0")
    }

    @Test
    fun fiveSeatBidCountsRivalTiesAtHalfAcrossAllReveals() {
        val state = fixture(Stage.TOKEN_PURCHASE, count = 5)

        val option =
            strategyBids(BotObservations.from(state, actor), state.viewForDecision(actor)).single {
                it.command == "buy-tokens 4"
            }

        assertThat(option.features).containsEntry("earlier", 0.4375)
    }

    @Test
    fun sixSeatModelFundsAdditionalTokens() {
        val state = fixture(Stage.TOKEN_PURCHASE, count = 6)

        val actual = responses(state)

        assertThat(actual).containsEntry("buy-tokens 14", "buy-tokens 16")
    }

    @Test
    fun pendingRivalBidCannotChangeTheAdjustment() {
        val state = fixture(Stage.TOKEN_PURCHASE)
        val id = state.playerIds[1]
        val rival = checkNotNull(state.players[id]) { "Expected a rival bidder." }
        val sealed = state.copy(players = state.players + (id to rival.copy(tokenPurchase = -10)))

        val actual = responses(sealed)

        assertThat(actual).isEqualTo(responses(state))
    }

    @Test
    fun commodityTimingReplacesOnlyPassAndTheCostlyClothSale() {
        val state = fixture(Stage.PLAY_CARDS)

        val actual = responses(state)

        assertThat(actual).containsExactly("pass", timber, cloth, timber)
    }

    @Test
    fun tiedLeadingRivalsIncludeTheRecipientOfTheClothPayout() {
        val state = fixture(Stage.PLAY_CARDS)

        val option =
            strategyCommodities(BotObservations.from(state, actor), state.viewForDecision(actor))
                .single { it.command == cloth }

        assertThat(option.features).containsEntry("leaderPayout", 20.0)
    }

    @Test
    fun finalCardSalesCannotFundLaterPurchasesOrSaveStabilizationCash() {
        val state = fixture(Stage.FINAL_CARD_PLAY).copy(currentEpoch = Epoch.THREE)

        val option =
            strategyCommodities(BotObservations.from(state, actor), state.viewForDecision(actor))
                .single { it.command == cloth }

        assertThat(option.features).containsEntry("reserveSaved", 0.0)
        assertThat(option.features).containsEntry("fundedPurchases", 0.0)
    }

    @Test
    fun commodityTimingIsLimitedToThreePlayers() {
        val state = fixture(Stage.PLAY_CARDS, count = 4)

        val actual = responses(state)

        assertThat(actual).isEmpty()
    }

    private fun responses(state: GameState) =
        StrategyPolicy.responses(
            BotObservations.from(state, actor),
            state.viewForDecision(actor),
            state.publiclyDiscardedCards,
        )

    private fun fixture(stage: Stage, count: Int = 3, cash: Int = 35): GameState {
        val base = purchaseFixture(count, cash = 45)
        val seats = base.playerIds
        val cards = listOf("timber", "armor", "stirrups", "cloth-wine", "war")
        val pool = if (stage == Stage.TOKEN_PURCHASE) 0 else 8
        val owner = checkNotNull(base.players[actor]) { "Expected the acting seat." }
        val buyer =
            owner.copy(
                hand = cards.map { HandCard("held-$it", CardData.definition(it)) },
                cash = cash,
                poolTokens = pool,
                stockTokens = 36 - pool,
            )
        return base.copy(
            stage = stage,
            turnNumber = 3,
            players = base.players + (actor to buyer),
            board =
                base.board
                    .placeMarker(ProvinceId("rome"), actor)
                    .board
                    .placeMarker(ProvinceId("florence"), seats[1])
                    .board,
            flow = TurnFlow(actor = actor, phaseStarted = true, phaseBookkeepingApplied = true),
            recentTokenPurchases =
                listOf(
                    seats.zip(listOf(-5, 4, 2, 2, 4, 8)).toMap(),
                    seats.zip(listOf(-3, 5, 4, 1, 6, 8)).toMap(),
                ),
        )
    }
}
