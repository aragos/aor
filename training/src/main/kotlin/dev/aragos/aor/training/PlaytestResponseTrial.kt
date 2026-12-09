package dev.aragos.aor.training

import com.fasterxml.jackson.annotation.JsonInclude
import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.Epoch
import dev.aragos.aor.EventId
import dev.aragos.aor.FinalAdvanceGuard
import dev.aragos.aor.GameState
import dev.aragos.aor.GameView
import dev.aragos.aor.MapRule
import dev.aragos.aor.PlayerId
import dev.aragos.aor.Stage
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotModel
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.BotPolicy
import dev.aragos.aor.ai.BotPurchaseFeature
import dev.aragos.aor.ai.CommodityChaseFeature
import dev.aragos.aor.ai.PersistentLowBidResponse
import dev.aragos.aor.ai.PhaseInitiativePolicy
import java.nio.file.Path
import java.time.Duration
import kotlin.math.min

/** Paired offline tests of specific reactions to low bidding and early advance investment. */
internal object PlaytestResponseTrial {
    private enum class Rival {
        ORDINARY,
        LOW_BID,
        INVESTOR,
        COMBINED,
    }

    private enum class ContestBidGuard(val setting: String) {
        NONE("none"),
        PRESERVE("preserve"),
        REQUIRE("require"),
    }

    private data class TraceOptions(
        val overseas: Boolean,
        val leaderEconomy: Boolean,
        val marketEconomy: Boolean,
        val expansionBonus: Boolean,
    )

    private data class Design(
        val name: String,
        val indulgence: Double,
        val counter: Double,
        val overseas: Double,
        val bidLoss: Int,
        val earlier: Double,
        val capitalVariation: Boolean,
        val patronage: Double = 0.0,
        val reliefTier: Double = 0.0,
        val peacefulChase: Double = 0.0,
        val contestedChase: Double = 0.0,
        val persistentLowBidMargin: Int = 0,
        val overseasContest: Double = 0.0,
        val economicWeights: Map<String, Double> = emptyMap(),
        /** Optional marker-income weight for games that begin with draw-three-keep-two. */
        val drawThreeMarkerIncome: Double? = null,
        /** Optional weight when an expansion decision offers one to three marker commitments. */
        val scarceMarketMarkerIncome: Double? = null,
        /** Additive marker-income weights for Epochs I, II and III in that order. */
        val markerIncomeEpochAdjustments: List<Double> = emptyList(),
        /** Weight on ordinary income from directly exposed own markets when valuing later order. */
        val secureMarkerIncome: Double = 0.0,
        /** Overrides the exposed-marker income weight for draw-three-keep-two games. */
        val drawThreeSecureMarkerIncome: Double? = null,
        /** Overrides the configured phase-order bias for single-card games. */
        val singleCardEarlier: Double? = null,
        /** Replace the ordinary timing value of available contests in the token bid. */
        val earlyCompetition: Double? = null,
        /** Whether a smaller bid must retain enough pool tokens for a forecast contest. */
        val contestBidGuard: ContestBidGuard = ContestBidGuard.NONE,
    ) {
        val controlsCards: Boolean
            get() = (economicWeights[OverseasPayoutPressure.feature] ?: 0.0) != 0.0

        val controlsExpansion: Boolean
            get() =
                scarceMarketMarkerIncome != null ||
                    markerIncomeEpochAdjustments.isNotEmpty() ||
                    (economicWeights[HELD_CONTESTED_CHASE] ?: 0.0) != 0.0 ||
                    (economicWeights[LandMarketExposure.thisTurn] ?: 0.0) != 0.0 ||
                    (economicWeights[LandMarketExposure.nextTurn] ?: 0.0) != 0.0 ||
                    (economicWeights[ExpansionBonusTrial.feature] ?: 0.0) != 0.0 ||
                    (economicWeights[RivalMarketIncome.feature] ?: 0.0) != 0.0 ||
                    (economicWeights[RivalMarketIncome.overseasFeature] ?: 0.0) != 0.0

        init {
            require(name.matches(Regex("[a-z][a-z0-9-]+"))) {
                "Response design needs a stable name."
            }
            require(
                listOf(indulgence, counter, overseas, overseasContest).all {
                    it.isFinite() && it in 0.0..8.0
                }
            ) {
                "Advance weights must be finite and in the response trial's tested range."
            }
            require(bidLoss in 0..8 && earlier in 0.0..2.0) {
                "Response bids require a loss cap of 0–8 and an order bias of 0–2."
            }
            require(secureMarkerIncome in 0.0..2.0 && (secureMarkerIncome == 0.0 || bidLoss > 0)) {
                "The exposed-marker income weight must be between zero and two and needs " +
                    "phase-aware bidding."
            }
            require(
                drawThreeSecureMarkerIncome == null ||
                    drawThreeSecureMarkerIncome in 0.0..2.0 && bidLoss > 0
            ) {
                "The draw-three exposed-marker income weight must be between zero and two and " +
                    "needs phase-aware bidding."
            }
            require(singleCardEarlier == null || singleCardEarlier in 0.0..2.0 && bidLoss > 0) {
                "Single-card order bias must be between zero and two and needs phase-aware bidding."
            }
            require(earlyCompetition == null || earlyCompetition in 0.0..2.0 && bidLoss > 0) {
                "Competition timing must be between zero and two and needs phase-aware bidding."
            }
            require(contestBidGuard == ContestBidGuard.NONE || bidLoss > 0) {
                "An affordable contest guard needs phase-aware bidding."
            }
            require(persistentLowBidMargin in 0..8) {
                "The persistent low-bid margin must be zero through eight tokens."
            }
            require(
                listOf(patronage, reliefTier, peacefulChase, contestedChase).all { it in 0.0..60.0 }
            ) {
                "Patronage, relief, and chase weights must be between zero and sixty."
            }
            require(
                economicWeights.all { (key, weight) ->
                    val maximum =
                        if (key == BotEconomicFeature.MARKET_MARKER_INCOME.key) 4.0 else 2.0
                    key in economicFeatures && weight in -2.0..maximum
                }
            ) {
                "Economic overrides require a supported feature and a weight from minus two to " +
                    "two. Marker income may be weighted up to four."
            }
            require(drawThreeMarkerIncome == null || drawThreeMarkerIncome in 0.0..4.0) {
                "Draw-three marker income must be between zero and four."
            }
            require(scarceMarketMarkerIncome == null || scarceMarketMarkerIncome in 0.0..4.0) {
                "Marker income with few expansion opportunities must be between zero and four."
            }
            require(
                markerIncomeEpochAdjustments.isEmpty() ||
                    markerIncomeEpochAdjustments.size == Epoch.entries.size &&
                        markerIncomeEpochAdjustments.all { it in -4.0..4.0 }
            ) {
                "Marker-income adjustments require a weight from minus four to four for each epoch."
            }
        }

        fun forOpening(drawThree: Boolean): Design =
            when {
                drawThree && drawThreeSecureMarkerIncome != null ->
                    copy(secureMarkerIncome = drawThreeSecureMarkerIncome)
                !drawThree && singleCardEarlier != null -> copy(earlier = singleCardEarlier)
                else -> this
            }

        fun model(base: BotModel, drawThree: Boolean): BotModel =
            base.copy(
                weights =
                    base.weights +
                        mapOf(
                            BotPurchaseFeature.INDULGENCE_SWING.key to indulgence,
                            BotPurchaseFeature.INDULGENCE_COUNTER.key to counter,
                            BotPurchaseFeature.OVERSEAS_ACCESS.key to overseas,
                            BotPurchaseFeature.OVERSEAS_CONTEST.key to overseasContest,
                            BotPurchaseFeature.PATRONAGE_ACCESS.key to patronage,
                            BotPurchaseFeature.RELIEF_TIER.key to reliefTier,
                            CommodityChaseFeature.PEACEFUL.key to peacefulChase,
                            CommodityChaseFeature.CONTESTED.key to contestedChase,
                        ) +
                        economicWeights +
                        if (drawThree && drawThreeMarkerIncome != null) {
                            mapOf(
                                BotEconomicFeature.MARKET_MARKER_INCOME.key to drawThreeMarkerIncome
                            )
                        } else emptyMap()
            )
    }

    private data class World(
        val configuration: TrainingConfiguration,
        val seed: Int,
        val seat: Int,
        val rival: Rival,
    )

    private data class Outcome(
        val winShare: Double,
        val rankReward: Double,
        val adversaryWinShare: Double,
        val decisions: Int,
        val earlierThanAdversary: Int,
        val comparedAuctions: Int,
        val indulgenceTurn: Int?,
        val navigationTurn: Int?,
        val newWorldTurn: Int?,
        val rivalIndulgenceSeenTurn: Int?,
        val rivalNavigationSeenTurn: Int?,
        val capital: String?,
        val openingMarketOffers: Int?,
        val patronageTurn: Int?,
        val leaderClaims: Int,
        val firstTierTurn: Int?,
        val miserySpacesBought: Int,
        val peacefulChasePurchases: Int,
        val contestedChasePurchases: Int,
        val chaseTokens: Int,
        val blackDeathPlays: Int,
        val blackDeathSelfOnlyPlays: Int,
        val optionalBlackDeathSelfOnlyPlays: Int,
        val marketCommitments: Int,
        val contestedMarketCommitments: Int,
        val meanMarketsAtTurnStart: Double,
        @get:JsonInclude(JsonInclude.Include.NON_NULL) val overseas: OverseasTrialTrace.Summary?,
        @get:JsonInclude(JsonInclude.Include.NON_NULL)
        val leaderEconomy: LeaderEconomyTrace.Summary?,
        @get:JsonInclude(JsonInclude.Include.NON_NULL)
        val marketEconomy: MarketEconomyTrace.Summary?,
        @get:JsonInclude(JsonInclude.Include.NON_NULL) val expansionBonusDraws: Int?,
    )

    private data class Pair(
        val world: World,
        val control: Outcome,
        val candidates: Map<String, Outcome>,
    )

    private const val HELD_CONTESTED_CHASE = "planning.heldContestedChase"

    private val economicFeatures =
        setOf(
            HELD_CONTESTED_CHASE,
            LandMarketExposure.thisTurn,
            LandMarketExposure.nextTurn,
            ExpansionBonusTrial.feature,
            RivalMarketIncome.feature,
            RivalMarketIncome.overseasFeature,
            OverseasPayoutPressure.feature,
            BotEconomicFeature.HELD_COMMODITY.key,
            BotEconomicFeature.PUBLIC_COMMODITY.key,
            BotEconomicFeature.COMMODITY_DENIAL.key,
            BotEconomicFeature.MARKET_MARKER_INCOME.key,
            BotEconomicFeature.CONTESTED_MARKER_INCOME.key,
            BotEconomicFeature.LEADING_RIVAL_PAYOUT.key,
            BotEconomicFeature.REACHABLE_RETENTION.key,
            "opponentCash",
        )
    private val guard = FinalAdvanceGuard(currentLead = 100, projectedLead = 250)
    private val blackDeathFeature = "card.${EventId.BLACK_DEATH.cardId}"
    private val standardInvestor = Design("investor", 4.5, 3.0, 1.5, 0, 0.0, false)
    private val baseline = Design("baseline", 0.0, 0.0, 0.0, 0, 0.0, false)

    fun run(arguments: List<String>) {
        val fields = arguments.chunked(2).associate { (key, value) -> key to value }
        fun argument(key: String) = requireNotNull(fields[key]) { "Response trial requires $key." }
        val source = Path.of(argument("--source"))
        val input = ObjectMapper().readTree(source.toFile())
        val seeds = input.path("seeds").asInt()
        val seed = input.path("seed").asInt(-1)
        val heldOut = input.path("heldOut").asBoolean()
        require(seeds in 1..64 && seed in 0..100_000_000) {
            "Response trial requires bounded seeds."
        }
        val counts = input.path("counts").map(JsonNode::asInt).toSet()
        val stride = input.path("stride").asInt(1)
        require(counts.isNotEmpty() && counts.all { it in 3..6 } && stride in 1..8) {
            "Response trial requires supported player counts and a configuration stride of 1–8."
        }
        val drawThree = input.booleanOption("drawThreeKeepTwo")
        val map =
            input["map"]?.let { value ->
                requireNotNull(
                    MapRule.entries.singleOrNull { it.commandValue == value.textValue() }
                ) {
                    "The response trial map must be standard or european."
                }
            }
        val traces =
            TraceOptions(
                overseas = input.booleanOption("trackOverseas") ?: false,
                leaderEconomy = input.booleanOption("trackLeaderEconomy") ?: false,
                marketEconomy = input.booleanOption("trackMarketEconomy") ?: false,
                expansionBonus = input.booleanOption("trackExpansionBonus") ?: false,
            )
        val configurations =
            TrainingMatrix.configurations
                .filter { setup ->
                    setup.playerCount in counts &&
                        (drawThree == null || setup.rules.drawThreeKeepTwo == drawThree)
                }
                .groupBy { it.playerCount to it.rules.drawThreeKeepTwo }
                .values
                .flatMap { group -> group.filterIndexed { index, _ -> index % stride == 0 } }
                .filter { setup -> map == null || setup.rules.map == map }
        val models = counts.associateWith { count ->
            val path =
                requireNotNull(input.path("models")["$count"]?.textValue()) {
                    "Response trial needs the pinned baseline for $count players."
                }
            TrainingArtifacts.readModel(source.resolveSibling(path))
        }
        val control = input["controlDesign"]?.let(::readDesign) ?: baseline
        val adoption = input["adoptedDesign"]?.let(::readDesign)
        val investor = input["investorDesign"]?.let(::readDesign) ?: standardInvestor
        val designs = input.path("designs").map(::readDesign)
        require(
            designs.size in 1..20 && designs.map(Design::name).distinct().size == designs.size
        ) {
            "Response trial needs 1–20 uniquely named designs."
        }
        val worlds = configurations.flatMap { setup ->
            val index = TrainingMatrix.configurations.indexOf(setup)
            Rival.entries.flatMap { rival ->
                (0 until seeds).map { repetition ->
                    World(
                        setup,
                        tournamentSeed(
                            seed + rival.ordinal * 19_000_037,
                            index,
                            repetition,
                            heldOut,
                        ),
                        (index + repetition + rival.ordinal) % setup.playerCount,
                        rival,
                    )
                }
            }
        }
        require(worlds.map(World::seed).distinct().size == worlds.size) {
            "Trial seeds must be distinct."
        }
        val artifacts = TrainingArtifacts(Path.of(argument("--output")))
        val started = System.nanoTime()
        val hours = argument("--hours").toDouble()
        val deadline = started + Duration.ofMillis((hours * 3_600_000).toLong()).toNanos()
        artifacts.write("design.json", input)
        var completed = 0
        val workers = argument("--workers").toInt()
        println(
            "Response trial: ${worlds.size} worlds, ${designs.size} candidates, $workers workers."
        )
        val rows =
            Tournaments(workers, deadline).use { tournaments ->
                // Each worker reuses a world and its one control across all candidates.
                tournaments.run(
                    worlds.map { world ->
                        {
                            val model =
                                checkNotNull(models[world.configuration.playerCount]) {
                                    "Every trial setup needs its baseline model."
                                }
                            Pair(
                                world,
                                play(
                                    world,
                                    control,
                                    adoption,
                                    investor,
                                    traces,
                                    model,
                                    deadline,
                                ),
                                designs.associate { design ->
                                    design.name to
                                        play(
                                            world,
                                            design,
                                            adoption,
                                            investor,
                                            traces,
                                            model,
                                            deadline,
                                        )
                                },
                            )
                        }
                    }
                ) {
                    completed++
                    if (completed % 64 == 0 || completed == worlds.size) {
                        val seconds = (System.nanoTime() - started) / 1e9
                        val games = completed * (1 + designs.size)
                        artifacts.write(
                            "progress.json",
                            mapOf(
                                "worlds" to completed,
                                "total" to worlds.size,
                                "games" to games,
                                "elapsedSeconds" to seconds,
                                "gamesPerSecond" to games / seconds,
                            ),
                        )
                        println("Response trial: $completed/${worlds.size} worlds, $games games.")
                    }
                }
            }
        val sorted = rows.sortedBy { it.world.seed }
        artifacts.write(
            "paired-worlds.json",
            sorted.map { pair ->
                mapOf(
                    "configuration" to pair.world.configuration.id,
                    "seed" to pair.world.seed,
                    "seat" to pair.world.seat,
                    "rival" to pair.world.rival,
                    "control" to pair.control,
                    "candidates" to pair.candidates,
                )
            },
        )
        artifacts.write(
            "finished.json",
            mapOf(
                "worlds" to sorted.size,
                "workers" to workers,
                "resolvedOrder" to true,
                "elapsedSeconds" to (System.nanoTime() - started) / 1e9,
            ),
        )
    }

    private fun JsonNode.booleanOption(field: String): Boolean? =
        this[field]?.let { value ->
            require(value.isBoolean) { "The response trial option $field must be a JSON boolean." }
            value.booleanValue()
        }

    private fun readDesign(row: JsonNode): Design =
        Design(
            name = row.path("name").asText(),
            indulgence = row.path("indulgence").asDouble(),
            counter = row.path("counter").asDouble(),
            overseas = row.path("overseas").asDouble(),
            bidLoss = row.path("bidLoss").asInt(),
            earlier = row.path("earlier").asDouble(),
            capitalVariation = row.path("capitalVariation").asBoolean(),
            patronage = row.path("patronage").asDouble(),
            reliefTier = row.path("reliefTier").asDouble(),
            peacefulChase = row.path("peacefulChase").asDouble(),
            contestedChase = row.path("contestedChase").asDouble(),
            persistentLowBidMargin = row.path("persistentLowBidMargin").asInt(),
            overseasContest = row.path("overseasContest").asDouble(),
            economicWeights =
                row.path("economicWeights").properties().associate { (key, value) ->
                    require(value.isNumber) { "Economic override $key must be numerical." }
                    key to value.doubleValue()
                },
            drawThreeMarkerIncome =
                row["drawThreeMarkerIncome"]?.let { weight ->
                    require(weight.isNumber) { "Draw-three marker income must be numerical." }
                    weight.doubleValue()
                },
            scarceMarketMarkerIncome =
                row["scarceMarketMarkerIncome"]?.let { weight ->
                    require(weight.isNumber) { "Marker income with few markets must be numerical." }
                    weight.doubleValue()
                },
            markerIncomeEpochAdjustments =
                row["markerIncomeEpochAdjustments"]
                    ?.let { weights ->
                        require(weights.isArray && weights.all(JsonNode::isNumber)) {
                            "Marker-income adjustments must be an array of numerical weights."
                        }
                        weights.map(JsonNode::doubleValue)
                    }
                    .orEmpty(),
            secureMarkerIncome =
                row["secureMarkerIncome"]?.let { weight ->
                    require(weight.isNumber) { "Secure marker income must be numerical." }
                    weight.doubleValue()
                } ?: 0.0,
            drawThreeSecureMarkerIncome =
                row["drawThreeSecureMarkerIncome"]?.let { weight ->
                    require(weight.isNumber) {
                        "Draw-three secure marker income must be numerical."
                    }
                    weight.doubleValue()
                },
            singleCardEarlier =
                row["singleCardEarlier"]?.let { weight ->
                    require(weight.isNumber) { "Single-card order bias must be numerical." }
                    weight.doubleValue()
                },
            earlyCompetition =
                row["earlyCompetition"]?.let { weight ->
                    require(weight.isNumber) { "Competition timing must be numerical." }
                    weight.doubleValue()
                },
            contestBidGuard =
                row["contestBidGuard"]?.let { value ->
                    requireNotNull(
                        ContestBidGuard.entries.firstOrNull { it.setting == value.textValue() }
                    ) {
                        "The contest bid guard must be none, preserve, or require."
                    }
                } ?: ContestBidGuard.NONE,
        )

    private fun play(
        world: World,
        design: Design,
        adoption: Design?,
        investor: Design,
        traces: TraceOptions,
        model: BotModel,
        deadline: Long,
    ): Outcome {
        val count = world.configuration.playerCount
        val drawThree = world.configuration.rules.drawThreeKeepTwo
        val adversary = (world.seat + 1) % count
        val opponentsInvest = world.rival in setOf(Rival.INVESTOR, Rival.COMBINED)
        val opponentsBidLow = world.rival in setOf(Rival.LOW_BID, Rival.COMBINED)
        // Ordinary tables adopt at every rival seat. In the other tables, rotate a specialist
        // into one seat while the remaining rivals continue to use the adopted policy.
        val policies =
            List(count) { seat ->
                when {
                    seat == world.seat -> design.takeUnless { it == baseline }
                    seat == adversary && (opponentsInvest || opponentsBidLow) ->
                        investor.takeIf { opponentsInvest }
                    else -> adoption
                }
            }
        val competitors = policies.map { policy ->
            Competitor(
                policy?.model(model, drawThree) ?: model,
                BotDifficulty.HARD,
            )
        }
        val controllers = buildMap {
            for (seat in competitors.indices) {
                val trial = policies[seat]
                val lowBid = seat == adversary && opponentsBidLow
                if (
                    count != 6 &&
                        trial?.bidLoss in listOf(null, 0) &&
                        trial?.capitalVariation != true &&
                        trial?.controlsExpansion != true &&
                        trial?.controlsCards != true &&
                        !lowBid
                )
                    continue
                put(
                    seat,
                    controller(
                        competitors[seat].model,
                        count,
                        trial?.forOpening(drawThree),
                        lowBid,
                    ),
                )
            }
        }
        var earlier = 0
        var compared = 0
        var lastSampledTurn: Int? = null
        var indulgence: Int? = null
        var navigation: Int? = null
        var newWorld: Int? = null
        var rivalIndulgence: Int? = null
        var rivalNavigation: Int? = null
        var capital: String? = null
        var openingMarketOffers: Int? = null
        var patronageTurn: Int? = null
        var leaderClaims = 0
        var firstTierTurn: Int? = null
        var miserySpacesBought = 0
        var peacefulChase = 0
        var contestedChase = 0
        var chaseTokens = 0
        var blackDeathPlays = 0
        var blackDeathSelfOnlyPlays = 0
        var optionalBlackDeathSelfOnlyPlays = 0
        var marketCommitments = 0
        var contestedMarketCommitments = 0
        var turnStartMarkets = 0
        var marketSampleTurns = 0
        val overseasTrace = if (traces.overseas) OverseasTrialTrace() else null
        val leaderTrace = if (traces.leaderEconomy) LeaderEconomyTrace() else null
        val marketTrace = if (traces.marketEconomy) MarketEconomyTrace(world.seat, count) else null
        var expansionBonusDraws = 0
        val observer =
            object : SimulationStateObserver {
                override val seat = world.seat

                override fun chosen(
                    state: GameState,
                    number: Int,
                    observation: BotObservation,
                    command: String,
                ) {
                    when (command) {
                        "buy-advance E" -> patronageTurn = state.turnNumber
                        "buy-advance F" -> indulgence = state.turnNumber
                        "buy-advance T" -> navigation = state.turnNumber
                        "buy-advance U" -> newWorld = state.turnNumber
                    }
                    if (command.startsWith("patronize ")) leaderClaims++
                    if (command.startsWith("relieve-misery ")) {
                        miserySpacesBought += command.substringAfter(' ').toInt()
                    }
                    if (command.startsWith("play ")) {
                        val features =
                            observation.candidates.firstOrNull { it.command == command }?.features
                        if (features != null && blackDeathFeature in features) {
                            blackDeathPlays++
                            val ownLoss = features[BotEconomicFeature.AREA_OWN_LOSS.key] ?: 0.0
                            val rivalsLoss =
                                features[BotEconomicFeature.AREA_OPPONENT_LOSS.key] ?: 0.0
                            if (ownLoss < 0.0 && rivalsLoss <= 0.0) {
                                blackDeathSelfOnlyPlays++
                                if (
                                    observation.candidates.any { blackDeathFeature !in it.features }
                                ) {
                                    optionalBlackDeathSelfOnlyPlays++
                                }
                            }
                        }
                    }
                    val player = state.playerState(state.playerIds[seat])
                    leaderTrace?.observe(state, player.player.id, command)
                    if (capital == null) capital = player.capital
                    if (firstTierTurn == null && player.advances.tierCount > 0) {
                        firstTierTurn = state.turnNumber
                    }
                    if (observation.decision == "expand") {
                        if (openingMarketOffers == null) {
                            openingMarketOffers = markerCommitmentOffers(observation)
                        }
                        val selected = observation.candidates.firstOrNull { it.command == command }
                        if (selected != null) {
                            val peaceful = CommodityChaseFeature.PEACEFUL.key in selected.features
                            val contested = CommodityChaseFeature.CONTESTED.key in selected.features
                            if (peaceful) peacefulChase++
                            if (contested) contestedChase++
                            if (peaceful || contested) chaseTokens += selected.tokenCost
                            if (BotEconomicFeature.MARKET_MARKER_INCOME.key in selected.features) {
                                marketCommitments++
                            }
                            if (
                                BotEconomicFeature.CONTESTED_MARKER_INCOME.key in selected.features
                            ) {
                                contestedMarketCommitments++
                            }
                        }
                    }
                    val rivalAdvances = state.playerState(state.playerIds[adversary]).advances
                    if (rivalIndulgence == null && rivalAdvances.owns(AdvanceId.HOLY_INDULGENCE)) {
                        rivalIndulgence = state.turnNumber
                    }
                    if (rivalNavigation == null && rivalAdvances.owns(AdvanceId.OCEAN_NAVIGATION)) {
                        rivalNavigation = state.turnNumber
                    }
                    if (lastSampledTurn == state.turnNumber) return
                    if (state.stage !in Stage.DRAW_CARD..Stage.EXPANSION) return
                    val order = state.turnOrder
                    if (order.isEmpty()) return
                    lastSampledTurn = state.turnNumber
                    marketSampleTurns++
                    turnStartMarkets += state.board.markerCount(player.player.id)
                    overseasTrace?.observe(state, player.player.id, state.playerIds[adversary])
                    val own = order.indexOf(player.player.id)
                    val rival = order.indexOf(state.playerIds[adversary])
                    if (own < 0 || rival < 0) return
                    compared++
                    if (own < rival) earlier++
                }
            }
        val terminal =
            Simulation(recordCoverage = false)
                .play(
                    world.configuration,
                    world.seed,
                    competitors,
                    deadline,
                    controllers = controllers,
                    stateObserver = observer,
                    finalAdvanceGuards = competitors.indices.associateWith { guard },
                    observeTransition =
                        if (marketTrace == null && !traces.expansionBonus) null
                        else
                            { before, entry, result ->
                                marketTrace?.observe(before, entry, result)
                                if (
                                    traces.expansionBonus &&
                                        ExpansionBonusTrial.earnedDraw(before, entry, world.seat)
                                ) {
                                    expansionBonusDraws++
                                }
                            },
                )
        return Outcome(
            terminal.winShare(world.seat),
            terminal.rankReward(world.seat),
            terminal.winShare(adversary),
            terminal.steps,
            earlier,
            compared,
            indulgenceTurn = indulgence,
            navigationTurn = navigation,
            newWorldTurn = newWorld,
            rivalIndulgenceSeenTurn = rivalIndulgence,
            rivalNavigationSeenTurn = rivalNavigation,
            capital = capital,
            openingMarketOffers = openingMarketOffers,
            patronageTurn = patronageTurn,
            leaderClaims = leaderClaims,
            firstTierTurn = firstTierTurn,
            miserySpacesBought = miserySpacesBought,
            peacefulChasePurchases = peacefulChase,
            contestedChasePurchases = contestedChase,
            chaseTokens = chaseTokens,
            blackDeathPlays = blackDeathPlays,
            blackDeathSelfOnlyPlays = blackDeathSelfOnlyPlays,
            optionalBlackDeathSelfOnlyPlays = optionalBlackDeathSelfOnlyPlays,
            marketCommitments = marketCommitments,
            contestedMarketCommitments = contestedMarketCommitments,
            meanMarketsAtTurnStart =
                turnStartMarkets.toDouble() / marketSampleTurns.coerceAtLeast(1),
            overseas = overseasTrace?.summary(),
            leaderEconomy = leaderTrace?.summary(),
            marketEconomy = marketTrace?.summary(),
            expansionBonusDraws = expansionBonusDraws.takeIf { traces.expansionBonus },
        )
    }

    private fun markerCommitmentOffers(observation: BotObservation): Int? =
        observation.expansionPlanning?.steps?.values?.count { it.markerCost > 0 }

    /**
     * Isolate the held-card payoff of chasing the same commodity an earlier rival expanded into.
     */
    private fun withHeldContestedChase(
        view: GameView,
        observation: BotObservation,
    ): BotObservation {
        val contested = CommodityChaseFeature.CONTESTED.key
        val ownPayout = BotEconomicFeature.HELD_COMMODITY.key
        if (observation.candidates.none { contested in it.features && ownPayout in it.features }) {
            return observation
        }
        // A market with several commodities can match the rival and our hand for different reasons.
        val singleCommodityMarkets =
            view.catalog
                ?.provinces
                .orEmpty()
                .filter { it.commodities.size == 1 }
                .map { "province.${it.id}" }
                .toSet()
        return observation.copy(
            candidates =
                observation.candidates.map { candidate ->
                    val gain = candidate.features[ownPayout] ?: 0.0
                    if (
                        gain > 0.0 &&
                            contested in candidate.features &&
                            candidate.group in singleCommodityMarkets
                    ) {
                        candidate.copy(
                            features =
                                candidate.features + (HELD_CONTESTED_CHASE to min(gain, 24.0))
                        )
                    } else candidate
                }
        )
    }

    private fun canAffordContest(view: GameView, ordinary: String): Boolean {
        val cheapestContest =
            view.expansionForecast?.contestedMarkets?.minOfOrNull { it.requiredTokens }
                ?: return false
        val amount = ordinary.substringAfter(' ').toInt()
        return view.tokenPurchaseOffers.single { it.amount == amount }.poolAfter >= cheapestContest
    }

    private fun controller(
        model: BotModel,
        count: Int,
        design: Design?,
        lowBid: Boolean,
    ): SimulationController {
        val base = PhaseInitiativePolicy.conservative
        val markerIncomeKey = BotEconomicFeature.MARKET_MARKER_INCOME.key
        fun withMarkerIncome(weight: Double): BotModel =
            model.copy(weights = model.weights + (markerIncomeKey to weight))
        val scarceMarketModel = design?.scarceMarketMarkerIncome?.let(::withMarkerIncome)
        val standardMarkerIncome = model.weights[markerIncomeKey] ?: 0.0
        val epochModels =
            design?.markerIncomeEpochAdjustments.orEmpty().map { adjustment ->
                if (adjustment == 0.0) model
                else withMarkerIncome((standardMarkerIncome + adjustment).coerceIn(0.0, 4.0))
            }
        val scoreHeldChases = (model.weights[HELD_CONTESTED_CHASE] ?: 0.0) != 0.0
        val scoreLandContests = (model.weights[LandMarketExposure.thisTurn] ?: 0.0) != 0.0
        val scoreFutureLandContests = (model.weights[LandMarketExposure.nextTurn] ?: 0.0) != 0.0
        val scoreExpansionBonus = (model.weights[ExpansionBonusTrial.feature] ?: 0.0) != 0.0
        val scoreIncomeDenial = (model.weights[RivalMarketIncome.feature] ?: 0.0) != 0.0
        val scoreOverseasDenial = (model.weights[RivalMarketIncome.overseasFeature] ?: 0.0) != 0.0
        val bidding =
            design
                ?.takeIf { it.bidLoss > 0 }
                ?.let {
                    val counter =
                        if (it.persistentLowBidMargin > 0) {
                            PersistentLowBidResponse(it.persistentLowBidMargin, it.earlier)
                        } else null
                    val phase =
                        PhaseInitiativePolicy.response(
                            maximumTokenLoss = it.bidLoss,
                            earlyBias = if (counter == null) it.earlier else .30,
                            lowBidResponse = counter,
                            secureMarkerIncome = it.secureMarkerIncome,
                        )
                    it.earlyCompetition?.let { competition ->
                        phase.copy(earlyCompetition = competition)
                    } ?: phase
                } ?: base
        val contestGuard = design?.contestBidGuard ?: ContestBidGuard.NONE
        val guardedBidding =
            if (contestGuard == ContestBidGuard.NONE) bidding
            else bidding.copy(allocation = bidding.allocation.copy(requireAffordableContest = true))
        return object : SimulationController {
            override fun usesDecisionViewOnly(): Boolean = true

            override fun usesExpansionBonus(): Boolean = scoreExpansionBonus

            override fun controls(decision: String): Boolean =
                when (decision) {
                    "buy-tokens" -> count == 6 || lowBid || (design?.bidLoss ?: 0) > 0
                    "bid-capital" -> lowBid || design?.capitalVariation == true
                    "expand" -> design?.controlsExpansion == true
                    "play-cards" -> design?.controlsCards == true
                    else -> false
                }

            override fun choose(decision: SimulationDecision): String {
                val observation = decision.observation
                if (observation.decision == "play-cards") {
                    return BotPolicy.choose(
                        OverseasPayoutPressure.project(decision.view, observation),
                        BotDifficulty.HARD,
                        decision.seed,
                        model,
                    )
                }
                if (observation.decision == "expand") {
                    val fewOffers = scarceMarketModel?.takeIf {
                        (markerCommitmentOffers(observation) ?: 0) in 1..3
                    }
                    val selected =
                        fewOffers ?: epochModels.getOrNull(decision.view.currentEpoch - 1) ?: model
                    val chaseObservation =
                        if (scoreHeldChases) withHeldContestedChase(decision.view, observation)
                        else observation
                    val landObservation =
                        if (scoreLandContests || scoreFutureLandContests)
                            LandMarketExposure.project(
                                decision.view,
                                chaseObservation,
                                includeThisTurn = scoreLandContests,
                                includeNextTurn = scoreFutureLandContests,
                            )
                        else chaseObservation
                    val scoredObservation =
                        if (scoreIncomeDenial || scoreOverseasDenial)
                            RivalMarketIncome.project(
                                decision.view,
                                landObservation,
                                ordinaryIncome = scoreIncomeDenial,
                                concentratedOverseasIncome = scoreOverseasDenial,
                            )
                        else landObservation
                    val bonus = decision.expansionBonus
                    val withBonus =
                        if (bonus == null) scoredObservation
                        else ExpansionBonusTrial.project(decision.view, bonus, scoredObservation)
                    return BotPolicy.choose(
                        withBonus,
                        BotDifficulty.HARD,
                        decision.seed,
                        selected,
                    )
                }
                val ordinary =
                    BotPolicy.choose(observation, BotDifficulty.HARD, decision.seed, model)
                val actor = PlayerId(observation.playerId)
                if (observation.decision == "bid-capital") {
                    if (!lowBid) {
                        return PhaseInitiativePolicy.varyCapitalBid(
                            observation,
                            ordinary,
                            decision.seed,
                        )
                    }
                    return observation.candidates
                        .firstOrNull { it.command == "bid-capital 0" }
                        ?.command ?: ordinary
                }
                if (lowBid && (decision.view.turnNumber ?: 0) >= 3) {
                    val previous =
                        decision.view.pastTokenPurchases
                            .takeLast(3)
                            .flatMap { bids ->
                                bids.filterKeys { it != actor }.values
                            }
                            .sorted()
                    val reference = previous.getOrNull(previous.size / 4) ?: 14
                    val target = min(13, reference - 1).coerceAtLeast(1)
                    return "buy-tokens $target"
                        .takeIf { bid -> observation.candidates.any { it.command == bid } }
                        ?: ordinary
                }
                val useGuard =
                    when (contestGuard) {
                        ContestBidGuard.NONE -> false
                        ContestBidGuard.PRESERVE -> canAffordContest(decision.view, ordinary)
                        ContestBidGuard.REQUIRE -> true
                    }
                return PhaseInitiativePolicy.bid(
                    decision.view,
                    actor,
                    ordinary,
                    decision.seed,
                    if (useGuard) guardedBidding else bidding,
                )
            }
        }
    }
}
