package dev.aragos.aor.training

import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.BoardCommand
import dev.aragos.aor.Entry
import dev.aragos.aor.ExpansionAction
import dev.aragos.aor.ExpansionOfferView
import dev.aragos.aor.GameState
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvincePieces
import dev.aragos.aor.Stage
import dev.aragos.aor.TextCodec
import java.nio.file.Path
import java.util.concurrent.Callable
import java.util.concurrent.Executors

/** Match future chance when replacing a human-table attack with a legal threat-directed attack. */
object FeedbackAttackStudy {
    private val json = ObjectMapper()

    @JvmStatic
    fun main(args: Array<String>) {
        require(args.size in 5..6) {
            "Supply the asset, game log, attack audit, threads, futures per origin, and resume index."
        }
        val policy = FeedbackWorker.load(Path.of(args[0]), 4)
        val log = json.readTree(Path.of(args[1]).toFile())
        val audited = json.readTree(Path.of(args[2]).toFile()).required("attacks")
        val threads = args[3].toInt()
        val samples = args[4].toInt()
        val start = args.getOrNull(5)?.toInt() ?: 0
        require(threads > 0 && samples in 2..4096) {
            "Use positive threads and 2 to 4,096 futures."
        }
        val selected =
            audited
                .filter {
                    !it.required("advanceCountLeaderTargeted").booleanValue() &&
                        it.required("advanceCountLeaderAttackAvailable").booleanValue()
                }
                .map { it.required("revision").intValue() }
                .toSet()
        var state = FeedbackLeaderStudy.initialState(log)
        val positions = buildList {
            for ((revision, entry) in FeedbackLeaderStudy.effectiveEntries(log)) {
                if (
                    revision in selected &&
                        entry is Entry.Action &&
                        entry.command is BoardCommand.Attack
                ) {
                    add(position(revision, state, entry))
                }
                state = state.step(entry)
            }
        }
        check(
            state.stage == Stage.FINISHED && positions.map(Position::revision).toSet() == selected
        ) {
            "Every audited attack must appear in the finished effective history."
        }
        require(start in 0..positions.size) { "The resume index must lie in the replay bank." }
        Executors.newFixedThreadPool(threads).use { pool ->
            for ((index, position) in positions.withIndex().drop(start)) {
                val results =
                    pool
                        .invokeAll(
                            (0 until samples).map { future ->
                                Callable {
                                    simulate(position, policy, 1820000000 + index * 4096 + future)
                                }
                            }
                        )
                        .map { it.get() }
                println(
                    json.writeValueAsString(
                        mapOf(
                            "revision" to position.revision,
                            "turn" to position.state.turnNumber,
                            "attacker" to position.state.playerState(position.actor).capital,
                            "arms" to position.arms,
                            "futures" to results,
                        )
                    )
                )
                System.out.flush()
            }
        }
    }

    private data class Target(val command: String, val tokens: Int, val chance: Double)

    private data class Position(
        val revision: Int,
        val state: GameState,
        val actor: PlayerId,
        val arms: Map<String, Target>,
    )

    private fun position(revision: Int, state: GameState, action: Entry.Action): Position {
        val actor = action.actor
        val rivals =
            state.players.filter { (id, player) ->
                id != actor && player.misery != MiseryStep.CHAOS
            }
        val topAdvances = rivals.values.maxOf { it.advances.owned.size }
        val leaders = rivals.filterValues { it.advances.owned.size == topAdvances }.keys
        val legal = state.legalChoices(actor).commands.toSet()
        val attacks =
            state.viewForDecision(actor).expansionOffers.filter {
                it.primaryAction == ExpansionAction.ATTACK && "attack ${it.destination}" in legal
            }
        fun target(offer: ExpansionOfferView): Target =
            Target(
                "attack ${offer.destination}",
                offer.requiredTokens,
                checkNotNull(offer.competitionWinProbability) {
                    "A legal attack must quote its dice odds."
                },
            )
        val recorded =
            target(attacks.single { "attack ${it.destination}" == action.command.toText() })
        val alternatives =
            attacks
                .filter { offer ->
                    val defenders =
                        when (val pieces = state.board.pieces[offer.destination]) {
                            is ProvincePieces.Marker -> setOf(pieces.owner)
                            is ProvincePieces.Tokens -> pieces.holdings.keys
                            null -> emptySet()
                        }
                    defenders.any { it in leaders }
                }
                .map(::target)
        check(alternatives.isNotEmpty()) {
            "Audited revision $revision must offer an attack on a leading rival."
        }
        val byCost =
            compareBy<Target> { it.tokens }.thenByDescending { it.chance }.thenBy { it.command }
        val comparable =
            alternatives
                .filter {
                    it.tokens <= recorded.tokens + 1 && it.chance >= recorded.chance - .10
                }
                .minWithOrNull(byCost)
        val highOdds = alternatives.minWith(compareByDescending<Target> { it.chance }.then(byCost))
        val arms = buildMap {
            put("recorded", recorded)
            put("leastCost", alternatives.minWith(byCost))
            put("bestOdds", highOdds)
            if (comparable != null) put("comparable", comparable)
        }
        return Position(revision, state, actor, arms)
    }

    private fun simulate(position: Position, policy: Competitor, seed: Int): Map<String, Any> {
        val players = position.state.header.players
        val focal = players.indexOfFirst { it.id == position.actor }
        val seats = List(players.size) { policy }
        val outcomes =
            position.arms.values.toSet().associateWith { target ->
                val state =
                    position.state.step(
                        TextCodec.parseAction(target.command, position.state, position.actor)
                    )
                val game = Simulation().continueFrom(state, seed, seats)
                mapOf("winShare" to game.winShare(focal), "rank" to game.rankReward(focal))
            }
        return mapOf(
            "seed" to seed,
            "arms" to
                position.arms.mapValues { (_, target) ->
                    checkNotNull(outcomes[target]) {
                        "Every distinct attack must have a simulated continuation."
                    }
                },
        )
    }
}
