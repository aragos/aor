package dev.aragos.aor.training

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.CardChoiceKind
import dev.aragos.aor.CardChoiceView
import dev.aragos.aor.CardOfferView
import dev.aragos.aor.CashChangeView
import dev.aragos.aor.Commodity
import dev.aragos.aor.DATA_VERSION
import dev.aragos.aor.ExpansionAction
import dev.aragos.aor.ExpansionBonusPlayerView
import dev.aragos.aor.ExpansionBonusView
import dev.aragos.aor.ExpansionOfferView
import dev.aragos.aor.GameView
import dev.aragos.aor.MarkerView
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PieceSide
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PlayerView
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.ProvinceView
import dev.aragos.aor.PublicCatalog
import dev.aragos.aor.RULES_VERSION
import dev.aragos.aor.RebuiltMarkerBonus
import dev.aragos.aor.RuleOptions
import dev.aragos.aor.Stage
import dev.aragos.aor.ai.BotCandidate
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotObservation
import kotlin.test.Test

class ExpansionMarkerIncomeTest {
    private val actor = PlayerId("p1")
    private val rival = PlayerId("p2")
    private val others = listOf(PlayerId("p3"), PlayerId("p4"))
    private val observation =
        BotObservation(
            playerId = actor.value,
            decision = "expand",
            context = emptyMap(),
            availableCash = 10,
            availableTokens = 8,
            candidates =
                listOf(
                    BotCandidate(
                        command = "place 4 florence",
                        features = mapOf(BotEconomicFeature.MARKET_MARKER_INCOME.key to 4.0),
                        tokenCost = 4,
                        group = "province.florence",
                    )
                ),
            rulesVersion = RULES_VERSION,
            dataVersion = DATA_VERSION,
        )
    private val overseasCapture =
        observation.copy(
            candidates =
                listOf(
                    observation.candidates
                        .single()
                        .copy(
                            command = "attack india",
                            group = "province.india",
                            features = mapOf(BotEconomicFeature.MARKET_MARKER_INCOME.key to 2.0),
                        )
                )
        )

    @Test
    fun marksTheIncomeOfAProvinceReachableFromALaterRivalsCapital() {
        val offers = LandMarketExposure.project(view(listOf(actor, rival), pool = 8), observation)

        assertThat(offers.candidates.single().features)
            .containsEntry(LandMarketExposure.thisTurn, 4.0)
    }

    @Test
    fun leavesTheIncomeAloneWhenTheRivalAlreadyHadItsTurn() {
        val offers = LandMarketExposure.project(view(listOf(rival, actor), pool = 8), observation)

        assertThat(offers).isEqualTo(observation)
    }

    @Test
    fun leavesTheIncomeAloneWhenTheRivalIsBelowTheAttackCostEstimate() {
        val offers = LandMarketExposure.project(view(listOf(actor, rival), pool = 7), observation)

        assertThat(offers).isEqualTo(observation)
    }

    @Test
    fun valuesNextTurnExposureEvenWhenTheRivalAlreadyActed() {
        val game = view(listOf(rival, actor), pool = 0)
        val offers = LandMarketExposure.project(game, observation, includeNextTurn = true)

        assertThat(offers.candidates.single().features)
            .containsEntry(LandMarketExposure.nextTurn, 4.0)
    }

    @Test
    fun lastRoundsHaveNoExposureAfterIncome() {
        val game = view(listOf(rival, actor), pool = 0).copy(currentEpoch = 3, deckRemaining = 0)

        assertThat(LandMarketExposure.project(game, observation, includeNextTurn = true))
            .isEqualTo(observation)
    }

    @Test
    fun creditsExpectedIncomeLostByTheMarkerDefender() {
        val game = occupiedBy(rival)
        val candidates =
            observation.candidates.map { candidate ->
                candidate.copy(
                    command = "attack florence",
                    features = mapOf(BotEconomicFeature.MARKET_MARKER_INCOME.key to 1.25),
                )
            }

        val offers = RivalMarketIncome.project(game, observation.copy(candidates = candidates))

        assertThat(offers.candidates.single().features)
            .containsEntry(RivalMarketIncome.feature, 1.25)
    }

    @Test
    fun ownMarkerHasNoRivalIncomeToDeny() {
        val offers = RivalMarketIncome.project(occupiedBy(actor), observation)

        assertThat(offers).isEqualTo(observation)
    }

    @Test
    fun partialPlacementDoesNotDenyIncome() {
        val game = occupiedBy(rival)
        val placement =
            observation.candidates
                .single()
                .copy(
                    command = "place 2 florence",
                    features = mapOf(BotEconomicFeature.MARKET_MARKER_INCOME.key to 0.0),
                )
        val partialOffer = observation.copy(candidates = listOf(placement))

        val offers = RivalMarketIncome.project(game, partialOffer)

        assertThat(offers).isEqualTo(partialOffer)
    }

    @Test
    fun defeatedRivalHasNoIncomeToDeny() {
        val game = occupiedBy(rival)
        val inactive =
            game.copy(
                players =
                    game.players.map { player ->
                        if (player.id == rival) player.copy(misery = MiseryStep.CHAOS) else player
                    }
            )

        val offers = RivalMarketIncome.project(inactive, observation)

        assertThat(offers).isEqualTo(observation)
    }

    @Test
    fun creditsBreakingAConcentratedFarEastHolding() {
        val game = occupiedBy(rival, listOf("india", "china"))

        val offers =
            RivalMarketIncome.project(
                game,
                overseasCapture,
                ordinaryIncome = false,
                concentratedOverseasIncome = true,
            )

        assertThat(offers.candidates.single().features)
            .containsEntry(RivalMarketIncome.overseasFeature, 2.0)
    }

    @Test
    fun marketsInDifferentRegionsDoNotCreateAConcentrationBonus() {
        val game = occupiedBy(rival, listOf("india", "north-america"))

        val offers =
            RivalMarketIncome.project(
                game,
                overseasCapture,
                ordinaryIncome = false,
                concentratedOverseasIncome = true,
            )

        assertThat(offers).isEqualTo(overseasCapture)
    }

    @Test
    fun discountsTheChoiceThatPaysTheConcentratedProducerMore() {
        val (game, cards) =
            commodityChoices(
                spice = listOf(CashChangeView(actor, 10, 18), CashChangeView(rival, 10, 42)),
                cloth = listOf(CashChangeView(rival, 10, 30)),
            )

        val offers = OverseasPayoutPressure.project(game, cards)
        val (spice, cloth) = offers.candidates

        assertThat(spice.features).containsEntry(OverseasPayoutPressure.feature, -24.0)
        assertThat(cloth.features).isEmpty()
    }

    @Test
    fun equalPayoutDoesNotDiscountTheChoice() {
        val (game, cards) =
            commodityChoices(
                spice = listOf(CashChangeView(actor, 10, 42), CashChangeView(rival, 20, 52)),
                cloth = emptyList(),
            )

        assertThat(OverseasPayoutPressure.project(game, cards)).isEqualTo(cards)
    }

    @Test
    fun valuesCapturingTheEarlierLeadersOnlyBonusMarkerByOfferedChance() {
        val india = ProvinceId("india")
        val game =
            view(listOf(rival, actor), pool = 0)
                .copy(expansionOffers = listOf(bonusOffer(india, attackChance = .5)))
        val bonus =
            ExpansionBonusView(
                listOf(ExpansionBonusPlayerView(rival, 1), ExpansionBonusPlayerView(actor, 0)),
                eligibleMarkers = mapOf(india to rival),
            )

        val offers = ExpansionBonusTrial.project(game, bonus, overseasCapture)

        assertThat(offers.candidates.single().features)
            .containsEntry(ExpansionBonusTrial.feature, 5.0)
    }

    @Test
    fun aPeacefulTieWithAnEarlierSeatDoesNotEarnTheBonus() {
        val game =
            view(listOf(rival, actor), pool = 0)
                .copy(expansionOffers = listOf(bonusOffer(ProvinceId("florence"))))
        val bonus =
            ExpansionBonusView(
                listOf(ExpansionBonusPlayerView(rival, 1), ExpansionBonusPlayerView(actor, 0))
            )

        assertThat(ExpansionBonusTrial.project(game, bonus, observation)).isEqualTo(observation)
    }

    @Test
    fun aRebuildExcludedByTheRulesReceivesNoBonusCredit() {
        val florence = ProvinceId("florence")
        val game =
            view(listOf(actor, rival), pool = 0)
                .copy(expansionOffers = listOf(bonusOffer(florence)))
        val bonus =
            ExpansionBonusView(
                listOf(ExpansionBonusPlayerView(actor, 0), ExpansionBonusPlayerView(rival, 0)),
                excludedRebuilds = setOf(florence),
            )

        assertThat(ExpansionBonusTrial.project(game, bonus, observation)).isEqualTo(observation)
    }

    private fun bonusOffer(province: ProvinceId, attackChance: Double? = null): ExpansionOfferView =
        ExpansionOfferView(
            destination = province,
            primaryAction =
                if (attackChance == null) ExpansionAction.PLACE else ExpansionAction.ATTACK,
            requiredTokens = 4,
            availablePool = 8,
            resultingPool = 4,
            establishesMarker = true,
            uncertain = attackChance != null,
            blockers = emptyList(),
            partialPlacements = emptyList(),
            shipping = null,
            incomeBefore = 19,
            incomeAfter = if (attackChance == null) 23 else null,
            reachable = true,
            competitionWinProbability = attackChance,
        )

    private fun commodityChoices(
        spice: List<CashChangeView>,
        cloth: List<CashChangeView>,
    ): Pair<GameView, BotObservation> {
        val spiceCommand = "play spice-cloth commodity spice"
        val clothCommand = "play spice-cloth commodity cloth"
        val offer =
            CardOfferView(
                reference = "spice-cloth",
                playable = true,
                blockers = emptyList(),
                choices =
                    listOf(
                        CardChoiceView(
                            CardChoiceKind.COMMODITY,
                            Commodity.SPICE.name,
                            spiceCommand,
                            cashChanges = spice,
                        ),
                        CardChoiceView(
                            CardChoiceKind.COMMODITY,
                            Commodity.CLOTH.name,
                            clothCommand,
                            cashChanges = cloth,
                        ),
                    ),
                commodities = setOf(Commodity.SPICE, Commodity.CLOTH),
                leaderDiscounts = emptyList(),
                provinceTargets = emptySet(),
                requiredTargetCount = null,
                protectionMax = null,
            )
        val game =
            occupiedBy(rival, listOf("india", "china"))
                .copy(stage = Stage.PLAY_CARDS, cardOffers = listOf(offer))
        val cards =
            observation.copy(
                decision = "play-cards",
                candidates =
                    listOf(
                        BotCandidate(spiceCommand, emptyMap()),
                        BotCandidate(clothCommand, emptyMap()),
                    ),
            )
        return game to cards
    }

    private fun occupiedBy(
        owner: PlayerId,
        provinces: List<String> = listOf("florence"),
    ): GameView =
        view(listOf(actor, rival), pool = 8)
            .copy(
                board =
                    provinces.map { province ->
                        ProvinceView(ProvinceId(province), MarkerView(owner, PieceSide.COLOURED))
                    }
            )

    private fun view(firstSeats: List<PlayerId>, pool: Int): GameView {
        val order = firstSeats + others
        return GameView(
            stage = Stage.EXPANSION,
            currentEpoch = 1,
            rules = RuleOptions(),
            ruleOptions = emptyList(),
            rebuiltMarkerBonus = RebuiltMarkerBonus.EXCLUDE,
            players =
                order.map { id ->
                    PlayerView(
                        id = id,
                        name = id.value,
                        cash = 10,
                        writtenCash = 10,
                        capital = "genoa".takeIf { id == rival },
                        handCount = 0,
                        poolTokens = if (id == rival) pool else 0,
                        boardMarkers = 1,
                        poolAvailable = true,
                    )
                },
            hand = emptyList(),
            capitalOrder = order,
            revealedBids = emptyMap(),
            turnNumber = 2,
            turnOrder = order,
            orderBoxes = order.withIndex().associate { (index, id) -> id to index + 1 },
            revealedTokenPurchases = emptyMap(),
            provisionalTieOrder = emptyList(),
            catalog = PublicCatalog.forPlayers(order.size),
        )
    }
}
