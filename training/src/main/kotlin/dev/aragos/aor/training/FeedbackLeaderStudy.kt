package dev.aragos.aor.training

import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.CardCommand
import dev.aragos.aor.CardKind
import dev.aragos.aor.Entry
import dev.aragos.aor.GameHeader
import dev.aragos.aor.GameState
import dev.aragos.aor.Player
import dev.aragos.aor.PlayerId
import dev.aragos.aor.Stage
import dev.aragos.aor.TextCodec
import dev.aragos.aor.TurnCommand
import dev.aragos.aor.ai.BotObservations
import java.nio.file.Path
import java.util.concurrent.Callable
import java.util.concurrent.Executors

/**
 * Offline follow-up to the first four-player playtest pair. Reports omit private card locations.
 */
object FeedbackLeaderStudy {
    private val json = ObjectMapper()
    private val timing = mapOf("planning.leaderTiming" to 1.0, "planning.retainedLeader" to 0.15)

    @JvmStatic
    fun main(args: Array<String>) {
        require(args.size in 4..6) {
            "Supply assets, thread count, sample size, mode and any required game logs."
        }
        val assets = Path.of(args[0])
        val threads = args[1].toInt()
        val samples = args[2].toInt()
        require(threads > 0 && samples > 1) {
            "Use positive threads and at least two matched samples."
        }
        val released = FeedbackWorker.load(assets.resolve("4-release.json"), 4)
        val challenger = FeedbackWorker.load(assets.resolve("4-bid-cards.json"), 4)
        Executors.newFixedThreadPool(threads).use { pool ->
            when (args[3]) {
                "replay" -> {
                    require(args.size == 6) { "Replay requires saved games 1 and 2 in that order." }
                    val positions =
                        origins(Path.of(args[4]), 1, setOf(159)) +
                            origins(Path.of(args[5]), 2, setOf(15, 59, 60, 121))
                    for (origin in positions) {
                        val policy = if (origin.game == 1) released else challenger
                        val rows =
                            pool
                                .invokeAll(
                                    (0 until samples).map { index ->
                                        Callable { branches(origin, policy, 1800000000 + index) }
                                    }
                                )
                                .map { it.get() }
                        publish(
                            mapOf(
                                "origin" to origin.label(),
                                "observed" to origin.observed,
                                "pairs" to rows,
                            )
                        )
                    }
                }
                "screen" -> {
                    val start = args.getOrNull(4)?.toInt() ?: 0
                    require(args.size <= 5 && start in 0..65535 && samples <= 65536 - start) {
                        "Screen needs a range entirely within the 65,536 reserved sample indices."
                    }
                    val prepared =
                        FeedbackWorker.load(assets.resolve("4-bid-cards.json"), 4, timing)
                    val matrix = FeedbackWorker.configurations(4)
                    for (block in (start until start + samples).chunked(64)) {
                        pool
                            .invokeAll(
                                block.map { index ->
                                    Callable {
                                        val config = matrix[index % matrix.size]
                                        val focal = (index + index / matrix.size) % 4
                                        // Offline development bank outside the campaign's positive
                                        // live ranges.
                                        val seed = Int.MIN_VALUE + index
                                        mapOf(
                                            "seed" to seed,
                                            "setup" to config.id,
                                            "seat" to focal,
                                            "control" to
                                                fresh(config, seed, focal, challenger, challenger),
                                            "timing" to
                                                fresh(config, seed, focal, challenger, prepared),
                                        )
                                    }
                                }
                            )
                            .forEach { publish(it.get()) }
                    }
                }
                "opening" -> {
                    require(args.size == 5) { "Opening requires the second saved game." }
                    val log = json.readTree(Path.of(args[4]).toFile())
                    val (prefix, turn) =
                        effectiveEntries(log).partition { (revision, _) -> revision < 8 }
                    val origin =
                        prefix.fold(initialState(log)) { state, (_, entry) -> state.step(entry) }
                    val bids =
                        turn
                            .takeWhile { (revision, entry) ->
                                revision == 8 && entry is Entry.Action
                            }
                            .map { (_, entry) -> entry as Entry.Action }
                    val focal = PlayerId("p2")
                    require(
                        origin.turnNumber == 1 &&
                            origin.playerState(focal).capital == "genoa" &&
                            bids.size == 4 &&
                            bids.single { it.actor == focal }.command.toText() == "buy-tokens 36"
                    ) {
                        "Opening requires Genoa's recorded 36-token purchase and its three rival bids."
                    }
                    pool
                        .invokeAll(
                            (0 until samples).map { index ->
                                Callable {
                                    opening(origin, bids, focal, challenger, 1810000000 + index)
                                }
                            }
                        )
                        .forEach { publish(it.get()) }
                }
                else -> error("Unknown leader study mode: ${args[3]}.")
            }
        }
    }

    private fun publish(row: Any) {
        println(json.writeValueAsString(row))
        System.out.flush()
    }

    private data class Origin(
        val game: Int,
        val revision: Int,
        val state: GameState,
        val action: Entry.Action,
        val card: String,
        val observed: LeaderReceipts,
    ) {
        fun label(): Map<String, Any> =
            mapOf(
                "game" to game,
                "revision" to revision,
                "turn" to checkNotNull(state.turnNumber) { "Leader plays require an active turn." },
                "card" to card,
                "seat" to action.actor.value,
            )
    }

    internal fun initialState(log: JsonNode): GameState {
        val header = log.required("header")
        fun option(name: String): Int? = header[name]?.takeUnless(JsonNode::isNull)?.intValue()
        return GameState(
            GameHeader(
                header.required("players").map {
                    val id = PlayerId(it.required("id").asText())
                    Player(id, id.value)
                },
                PlayerId(header.required("creatorId").asText()),
                header.required("rulesVersion").asText(),
                header.required("dataVersion").asText(),
                option("drawRenaissanceFromTurn") ?: 1,
                option("darkCaravanFromTurn"),
                option("automaticChaosOrderFromTurn"),
            )
        )
    }

    private fun origins(path: Path, game: Int, revisions: Set<Int>): List<Origin> {
        val log = json.readTree(path.toFile())
        var state = initialState(log)
        val origins = mutableListOf<Origin>()
        for ((id, entry) in effectiveEntries(log)) {
            if (entry is Entry.Action) {
                val play = entry.command as? CardCommand.PlayCard
                if (id in revisions && play != null) {
                    val card =
                        state
                            .playerState(entry.actor)
                            .hand
                            .single {
                                it.reference == play.reference
                            }
                            .definition
                    check(card.kind == CardKind.LEADER) { "Revision $id must play a leader." }
                    origins.add(Origin(game, id, state, entry, card.id, LeaderReceipts()))
                }
                origins
                    .filter { it.state.turnNumber == state.turnNumber }
                    .forEach {
                        it.observed.observe(state, entry, it.card, it.action.actor)
                    }
            }
            state = state.step(entry)
        }
        check(state.stage == Stage.FINISHED && origins.map(Origin::revision).toSet() == revisions) {
            "Game $game must replay to completion and include every study origin."
        }
        return origins
    }

    /** Revisions store deltas, including suffix truncations from a withdrawn submission. */
    internal fun effectiveEntries(log: JsonNode): List<Pair<Int, Entry>> = buildList {
        check(log.required("baseRevision").asInt() == 0) { "Study needs the full game history." }
        var parent: Int? = null
        for (revision in log.required("revisions")) {
            val id = revision.required("id").asInt()
            check(revision["parent"]?.takeUnless(JsonNode::isNull)?.asInt() == parent) {
                "Study needs a contiguous revision chain."
            }
            revision["replaceFrom"]?.takeUnless(JsonNode::isNull)?.asInt()?.let { start ->
                check(start in 0..size) { "Revision $id truncates outside the effective log." }
                subList(start, size).clear()
            }
            revision.required("entries").forEach { add(id to TextCodec.parse(it.asText())) }
            parent = id
        }
    }

    private class LeaderReceipts {
        var ownSavings = 0
            private set

        var rivalSavings = 0
            private set

        var rivalClaims = 0
            private set

        var fees = 0
            private set

        fun observe(state: GameState, action: Entry.Action, card: String, owner: PlayerId) {
            val leader =
                state.effects.leaders.firstOrNull {
                    it.leader.cardId == card && it.owner == owner
                } ?: return
            when (val command = action.command) {
                is CardCommand.PatronizeLeader ->
                    if (command.leader == leader.leader) {
                        rivalClaims++
                        fees += leader.protectionCash
                    }
                is TurnCommand.BuyAdvance -> {
                    val quote =
                        state
                            .viewForDecision(action.actor)
                            .advanceOffers
                            .firstOrNull {
                                it.advance.letter == command.letter
                            }
                            ?.priceBreakdown ?: return
                    if (quote.leaders.none { it.leaderCardId == card }) return
                    val savings =
                        quote
                            .copy(leaders = quote.leaders.filterNot { it.leaderCardId == card })
                            .price - quote.price
                    if (action.actor == owner) ownSavings += savings else rivalSavings += savings
                }
                else -> Unit
            }
        }
    }

    private fun branches(origin: Origin, policy: Competitor, seed: Int): Map<String, Any> {
        val owner = origin.action.actor
        val ordinary = origin.action.command.toText()
        val observed = BotObservations.from(origin.state, owner)
        val commands =
            listOf("played" to ordinary, "pass" to "pass") +
                listOf(5, 10, 20).mapNotNull { cash ->
                    val text = "$ordinary protect $cash"
                    ("protect-$cash" to text).takeIf {
                        observed.candidates.any { it.command == text }
                    }
                }
        val focal = origin.state.header.players.indexOfFirst { it.id == owner }
        val seats = List(origin.state.header.players.size) { policy }
        return mapOf(
            "seed" to seed,
            "branches" to
                commands.associate { (name, text) ->
                    val receipts = LeaderReceipts()
                    val applied =
                        origin.state.step(TextCodec.parseAction(text, origin.state, owner))
                    val result =
                        Simulation().continueFrom(applied, seed, seats) { state, action ->
                            if (state.turnNumber == origin.state.turnNumber) {
                                receipts.observe(state, action, origin.card, owner)
                            }
                        }
                    name to
                        mapOf(
                            "winShare" to result.winShare(focal),
                            "rank" to result.rankReward(focal),
                            "score" to result.scores[focal].total,
                            "receipts" to receipts,
                        )
                },
        )
    }

    private fun opening(
        origin: GameState,
        bids: List<Entry.Action>,
        focal: PlayerId,
        policy: Competitor,
        seed: Int,
    ): Map<String, Any> {
        val index = origin.header.players.indexOfFirst { it.id == focal }
        val seats = List(origin.header.players.size) { policy }
        val variants =
            listOf(20, 24, 30, 36).associateWith { tokens ->
                val applied =
                    bids.fold(origin) { current, bid ->
                        val action =
                            if (bid.actor == focal) {
                                TextCodec.parseAction("buy-tokens $tokens", current, focal)
                            } else bid
                        current.step(action)
                    }
                var nextTurnCash: Int? = null
                var nextTurnMarkers: Int? = null
                val result =
                    Simulation().continueFrom(applied, seed, seats) { state, _ ->
                        if (state.turnNumber == 2 && nextTurnCash == null) {
                            nextTurnCash = state.playerState(focal).cash
                            nextTurnMarkers = state.board.markerCount(focal)
                        }
                    }
                mapOf(
                    "winShare" to result.winShare(index),
                    "rank" to result.rankReward(index),
                    "turn2Cash" to nextTurnCash,
                    "turn2Markers" to nextTurnMarkers,
                )
            }
        return mapOf("seed" to seed, "bids" to variants)
    }

    private fun fresh(
        config: TrainingConfiguration,
        seed: Int,
        focal: Int,
        baseline: Competitor,
        policy: Competitor,
    ): Map<String, Any> {
        val seats = List(4) { if (it == focal) policy else baseline }
        val receipts = LeaderReceipts()
        val owner = PlayerId("p${focal + 1}")
        val played = linkedMapOf<Pair<Int?, String>, Int>()
        val result =
            Simulation().play(config, seed, seats, collectCoverage = false) { state, action ->
                val play = action.command as? CardCommand.PlayCard
                if (action.actor == owner && play != null) {
                    val card =
                        state.playerState(owner).hand.single { it.reference == play.reference }
                    if (card.definition.kind == CardKind.LEADER) {
                        played[state.turnNumber to card.definition.id] = 0
                    }
                }
                state.effects.leaders
                    .filter { it.owner == owner }
                    .forEach { leader ->
                        val card = leader.leader.cardId
                        val before = receipts.ownSavings
                        receipts.observe(state, action, card, owner)
                        val key = state.turnNumber to card
                        if (key in played)
                            played[key] = (played[key] ?: 0) + receipts.ownSavings - before
                    }
            }
        return mapOf(
            "winShare" to result.winShare(focal),
            "rank" to result.rankReward(focal),
            "plays" to played.size,
            "unused" to played.values.count { it == 0 },
            "receipts" to receipts,
        )
    }
}
