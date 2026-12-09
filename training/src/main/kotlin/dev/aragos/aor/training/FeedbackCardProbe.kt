package dev.aragos.aor.training

import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.CardCommand
import dev.aragos.aor.Entry
import dev.aragos.aor.GameState
import dev.aragos.aor.PlayerId
import dev.aragos.aor.Stage
import dev.aragos.aor.TextCodec
import java.nio.file.Path
import java.util.concurrent.Callable
import java.util.concurrent.Executors

/** Checks the other card-play decisions flagged in the first human feedback game. */
object FeedbackCardProbe {
    private val json = ObjectMapper()
    private val caseIds = mapOf(10 to "wine", 107 to "stirrups", 330 to "papal-decree")

    @JvmStatic
    fun main(args: Array<String>) {
        require(args.size == 5) {
            "Supply asset, saved game, thread count, futures, and resume index."
        }
        val policy = FeedbackWorker.load(Path.of(args[0]), 4)
        val log = json.readTree(Path.of(args[1]).toFile())
        val threads = args[2].toInt()
        val futures = args[3].toInt()
        val start = args[4].toInt()
        require(threads > 0 && futures in 2..4096 && start in 0..caseIds.size) {
            "Use positive threads, a bounded seed bank, and a valid resume position."
        }
        var state = FeedbackLeaderStudy.initialState(log)
        val cases = buildList {
            for ((revision, entry) in FeedbackLeaderStudy.effectiveEntries(log)) {
                val label = caseIds[revision]
                if (label != null && entry is Entry.Action) {
                    val play = entry.command as? CardCommand.PlayCard
                    if (play != null) add(Origin(revision, label, state, entry.actor, play))
                }
                state = state.step(entry)
            }
        }
        check(
            state.stage == Stage.FINISHED && cases.map(Origin::revision).toSet() == caseIds.keys
        ) {
            "The completed replay must contain all flagged card choices."
        }
        Executors.newFixedThreadPool(threads).use { pool ->
            for ((index, origin) in cases.withIndex().drop(start)) {
                val rows =
                    pool
                        .invokeAll(
                            (0 until futures).map { i ->
                                Callable { simulate(origin, policy, 1830000000 + index * 4096 + i) }
                            }
                        )
                        .map { it.get() }
                println(
                    json.writeValueAsString(
                        mapOf(
                            "revision" to origin.revision,
                            "case" to origin.label,
                            "rows" to rows,
                        )
                    )
                )
                System.out.flush()
            }
        }
    }

    private data class Origin(
        val revision: Int,
        val label: String,
        val state: GameState,
        val actor: PlayerId,
        val recorded: CardCommand.PlayCard,
    )

    private fun simulate(origin: Origin, policy: Competitor, seed: Int): Map<String, Any> {
        val players = origin.state.header.players
        val focal = players.indexOfFirst { it.id == origin.actor }
        val count = players.size
        val turn = origin.state.turnNumber
        val reference = origin.recorded.reference
        val commandPrefix = "play $reference"
        fun isHeld(command: String): Boolean =
            command == commandPrefix || command.startsWith("$commandPrefix ")
        val hold =
            policy.copy(
                filterCandidates = { observation, view ->
                    if (view.turnNumber != turn || observation.decision != "play-cards") observation
                    else
                        observation.copy(
                            candidates = observation.candidates.filterNot { isHeld(it.command) },
                            leaderPlanning =
                                observation.leaderPlanning?.let { planning ->
                                    planning.copy(
                                        cashCards = planning.cashCards.filterNot(::isHeld).toSet()
                                    )
                                },
                        )
                }
            )
        val ordinary = List(count) { policy }
        val held = List(count) { if (it == focal) hold else policy }
        fun result(state: GameState, seats: List<Competitor>): Map<String, Double> {
            val game = Simulation().continueFrom(state, seed, seats)
            return mapOf("winShare" to game.winShare(focal), "rank" to game.rankReward(focal))
        }
        val arms = buildMap {
            val command = origin.recorded.toText()
            put(
                "recorded",
                result(origin.state.step(Entry.Action(origin.actor, origin.recorded)), ordinary),
            )
            put("hold", result(origin.state, held))
            if (origin.label == "papal-decree") {
                val alternatives =
                    origin.state.legalChoices(origin.actor).commands.filter {
                        it.startsWith("$commandPrefix category ") && it != command
                    }
                for (alternative in alternatives) {
                    val action = TextCodec.parseAction(alternative, origin.state, origin.actor)
                    put(
                        alternative.substringAfterLast(' '),
                        result(origin.state.step(action), ordinary),
                    )
                }
            }
        }
        return mapOf("seed" to seed, "arms" to arms)
    }
}
