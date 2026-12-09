package dev.aragos.aor.training

import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.DATA_VERSION
import dev.aragos.aor.GameView
import dev.aragos.aor.RULES_VERSION
import dev.aragos.aor.RuleOptions
import dev.aragos.aor.TextCodec
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotModels
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.CheckpointPolicy
import dev.aragos.aor.ai.MarketProfile
import java.nio.file.Files
import java.nio.file.Path
import java.util.concurrent.Callable
import java.util.concurrent.Executors

/** A persistent worker accepts one newline-delimited paired batch at a time on standard input. */
object FeedbackWorker {
    private val json = ObjectMapper()
    private val checkpointName = Regex("[a-z0-9]+(?:-[a-z0-9]+)*")

    @JvmStatic
    fun main(args: Array<String>) {
        if (args.singleOrNull() == "patronage") {
            println(json.writeValueAsString((4..6).map(::patronage)))
            return
        }
        require(args.size == 2) { "Supply the frozen asset directory and worker thread count." }
        val directory = Path.of(args[0])
        val threads = args[1].toInt()
        require(threads > 0) { "At least one game thread is required." }
        val policies =
            (4..6).associateWith { count ->
                val names =
                    listOf("release", "cards", "bid", "bid-cards") +
                        listOf("prior").filter { count == 6 }
                names
                    .associateWith { name -> load(directory.resolve("$count-$name.json"), count) }
                    .toMutableMap()
            }
        Executors.newFixedThreadPool(threads).use { pool ->
            System.`in`.bufferedReader().forEachLine { line ->
                val job = json.readTree(line)
                val count = job.required("count").intValue()
                val assets = requireNotNull(policies[count]) { "Unsupported feedback table size." }
                val name = job.required("candidate").asText()
                require(checkpointName.matches(name)) { "Invalid candidate checkpoint name." }
                val candidate =
                    assets.getOrPut(name) {
                        val path = directory.resolve("$count-$name.json")
                        require(Files.isRegularFile(path)) { "Unknown candidate checkpoint $name." }
                        load(path, count)
                    }
                val roster = Roster.valueOf(job.required("roster").textValue().uppercase())
                val matrix = configurations(count)
                val setups =
                    if (job.path("pilotLayout").asBoolean()) {
                        matrix.shuffled(java.util.Random(29011L + 31 * count + 5))
                    } else matrix
                val jobs =
                    job.required("deals").map { deal ->
                        Callable {
                            val seed = deal.required("seed").intValue()
                            val seat = deal.required("seat").intValue()
                            val setup = setups[deal.required("setup").intValue()]
                            val release =
                                checkNotNull(assets["release"]) { "Missing released policy." }
                            val control =
                                if (roster == Roster.PRIOR) {
                                    checkNotNull(assets["prior"]) {
                                        "Missing previous six-player finalist."
                                    }
                                } else release
                            val proxy =
                                if (roster.humanStyle) {
                                    val bids = deal.path("bids").map(JsonNode::intValue)
                                    checkNotNull(assets["cards"]) { "Missing card-buying rival." }
                                        .copy(
                                            response = { observation, view, ordinary ->
                                                proxyChoice(
                                                    observation,
                                                    view,
                                                    ordinary,
                                                    seed,
                                                    bids,
                                                    roster,
                                                )
                                            }
                                        )
                                } else null
                            fun play(policy: Competitor): Double {
                                val seats =
                                    List(count) { index ->
                                        when {
                                            proxy != null -> if (index == seat) proxy else policy
                                            index == seat -> policy
                                            else -> release
                                        }
                                    }
                                return Simulation()
                                    .play(setup, seed, seats, collectCoverage = false)
                                    .winShare(seat)
                            }
                            val baseline = deal["control"]?.doubleValue() ?: play(control)
                            listOf(seed, baseline, play(candidate))
                        }
                    }
                val rows = pool.invokeAll(jobs).map { it.get() }
                println(
                    json.writeValueAsString(mapOf("job" to job.required("job"), "rows" to rows))
                )
                System.out.flush()
            }
        }
    }

    private enum class Roster(val humanStyle: Boolean) {
        SCRIPT(true),
        TRACE(true),
        SELF(false),
        PRIOR(false),
    }

    internal fun load(
        path: Path,
        count: Int,
        adjustments: Map<String, Double> = emptyMap(),
    ): Competitor {
        val asset = json.readTree(path.toFile())
        require(
            asset.required("rulesVersion").asText() == RULES_VERSION &&
                asset.required("dataVersion").asText() == DATA_VERSION
        ) {
            "The frozen opponent asset must match the worker's rules and catalog."
        }
        val model =
            BotModels.fromSerializedWeights(
                asset.required("weights").properties().associate { (name, value) ->
                    name to value.doubleValue()
                } + adjustments,
                asset.required("schemaVersion").intValue(),
            )
        val profile =
            asset["marketProfile"]?.let {
                MarketProfile(
                    it.required("markerScale").doubleValue(),
                    it.required("commodityScale").doubleValue(),
                    it.required("earlyShift").doubleValue(),
                    it.required("expansion").map(JsonNode::doubleValue),
                )
            } ?: MarketProfile()
        val targeting = asset["attackTargeting"]?.asText()?.let(FeedbackAttackResponse::valueOf)
        return Competitor(
            model,
            BotDifficulty.HARD,
            CheckpointPolicy(
                model,
                count,
                market = true,
                profile = profile,
                lateTokenFloor = asset.path("lateTokenFloor").asBoolean(),
            ),
            response =
                targeting?.let { it::choose }
                    ?: if (asset.path("decreePressure").asBoolean()) FeedbackDecreeResponse::choose
                    else null,
            filterCandidates =
                when {
                    asset.path("paidPatronageGuard").asBoolean() -> FeedbackPatronageGuard::filter
                    asset.path("earlyWineHold").asBoolean() -> FeedbackWineHold::filter
                    else -> null
                },
        )
    }

    internal fun configurations(count: Int): List<TrainingConfiguration> =
        TrainingMatrix.configurations
            .filter { it.playerCount == count }
            .flatMap { configuration ->
                listOf(false, true).mapNotNull { draw ->
                    val rules = configuration.rules.copy(drawThreeKeepTwo = draw)
                    configuration.copy(rules = rules).takeIf { rules.supportsInitialDeal(count) }
                }
            }

    internal fun withTraceRival(policy: Competitor, seed: Int, bids: List<Int>): Competitor =
        policy.copy(
            response = { observation, view, ordinary ->
                proxyChoice(observation, view, ordinary, seed, bids, Roster.TRACE)
            }
        )

    /** The rival observes its own current resources. Recorded schedules end at their last bid. */
    private fun proxyChoice(
        observation: BotObservation,
        view: GameView,
        ordinary: String,
        seed: Int,
        bids: List<Int>,
        roster: Roster,
    ): String {
        val turn = view.turnNumber ?: return ordinary
        val proposed =
            when (observation.decision) {
                "buy-tokens" -> {
                    val target =
                        if (roster == Roster.TRACE) bids.getOrNull(turn - 1) ?: return ordinary
                        else
                            when (turn) {
                                1,
                                3 -> 16
                                2 -> 13
                                else -> 32
                            }
                    val stock = observation.context["stock"]?.toInt() ?: return ordinary
                    "buy-tokens ${minOf(target, stock, (observation.availableCash - 10).coerceAtLeast(0))}"
                }
                "expand" -> {
                    if (
                        view.expansionCardCost != 3 ||
                            Math.floorMod(mix(0x6a03a215 + seed + turn * 0x27d4eb2d), 3) != 0
                    )
                        return ordinary
                    "buy-expansion-card"
                }
                "play-cards" -> ordinary.substringBefore(" protect ") + " protect 5"
                else -> return ordinary
            }
        return if (observation.candidates.any { it.command == proposed }) proposed else ordinary
    }

    private fun mix(value: Int): Int {
        val first = (value xor (value ushr 16)) * 0x7feb352d
        val second = (first xor (first ushr 15)) * 0x846ca68b.toInt()
        return second xor (second ushr 16)
    }

    /**
     * Compare affordable advances before and after paying for a protected leader in a legal
     * fixture.
     */
    private fun patronage(count: Int): Map<String, Any> {
        val positions = BotDecisionCurriculum.positions(count, RuleOptions.AH1996)
        val state = positions.first { position ->
            val actor = position.flow.actor ?: return@first false
            position.viewForDecision(actor).patronageOffers.any { it.cost > 0 }
        }
        val actor =
            checkNotNull(state.flow.actor) { "A Patronage fixture requires a deciding buyer." }
        val before = state.viewForDecision(actor)
        val claim = before.patronageOffers.first { it.cost > 0 }
        val after =
            state.step(TextCodec.parseAction(claim.command, state, actor)).viewForDecision(actor)
        val prices = before.advanceOffers.associate { it.advance to it.price }
        val savings =
            after.advanceOffers
                .filter { it.unavailableReason == null }
                .mapNotNull {
                    val price = it.price ?: return@mapNotNull null
                    val prior = prices[it.advance] ?: return@mapNotNull null
                    if (prior > price) it.advance.letter to prior - price else null
                }
                .toMap()
        return mapOf(
            "count" to count,
            "claim" to claim.command,
            "fee" to claim.cost,
            "recipient" to claim.recipient.value,
            "discountOnAffordableNextPurchase" to savings,
        )
    }
}
