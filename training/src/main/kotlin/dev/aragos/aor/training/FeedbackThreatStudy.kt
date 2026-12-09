package dev.aragos.aor.training

import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.BoardCommand
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ScoreView
import java.nio.file.Path
import java.util.concurrent.Callable
import java.util.concurrent.Executors

/**
 * Scores public threat signals against the strongest eventual rival, without changing decisions.
 */
object FeedbackThreatStudy {
    private val json = ObjectMapper()

    @JvmStatic
    fun main(args: Array<String>) {
        require(args.size in 4..5) {
            "Supply an asset directory, threads, range start, length, and optional trace schedules."
        }
        val assets = Path.of(args[0])
        val threads = args[1].toInt()
        val start = args[2].toInt()
        val size = args[3].toInt()
        val schedules =
            args.getOrNull(4)?.let { path ->
                json.readTree(Path.of(path).toFile()).required("schedules")
            }
        require(threads > 0 && start in 0..65535 && size in 1..65536 - start) {
            "Supply positive threads and a nonempty range inside the study's seed bank."
        }
        val scenarios = (4..6).flatMap(FeedbackWorker::configurations)
        val policies =
            (4..6).associateWith { count ->
                FeedbackWorker.load(assets.resolve("$count-release.json"), count)
            }
        val proxies =
            if (schedules == null) emptyMap()
            else
                (4..6).associateWith { count ->
                    FeedbackWorker.load(assets.resolve("$count-cards.json"), count)
                }
        Executors.newFixedThreadPool(threads).use { pool ->
            for (block in (start until start + size).chunked(64)) {
                pool
                    .invokeAll(
                        block.map { index ->
                            Callable {
                                val configuration = scenarios[index % scenarios.size]
                                val count = configuration.playerCount
                                val policy =
                                    checkNotNull(policies[count]) {
                                        "Every study table has a checkpoint."
                                    }
                                val seed =
                                    (if (schedules == null) -1960000000 else -1920000000) + index
                                val seats =
                                    if (schedules == null) List(count) { policy }
                                    else {
                                        val bank = schedules.required(count.toString())
                                        val rotation = index / scenarios.size
                                        val contributor = (index + rotation) % bank.size()
                                        val traces = bank[contributor]
                                        val bids =
                                            traces[(index / bank.size() + rotation) % traces.size()]
                                                .map { it.intValue() }
                                        val proxy =
                                            checkNotNull(proxies[count]) {
                                                "Every trace roster needs a proxy."
                                            }
                                        val focal = (index % scenarios.size + rotation) % count
                                        List(count) { seat ->
                                            if (seat == focal)
                                                FeedbackWorker.withTraceRival(proxy, seed, bids)
                                            else policy
                                        }
                                    }
                                mapOf(
                                    "seed" to seed,
                                    "count" to count,
                                    "samples" to evaluate(configuration, seed, seats),
                                )
                            }
                        }
                    )
                    .forEach { println(json.writeValueAsString(it.get())) }
                System.out.flush()
            }
        }
    }

    private data class Rival(val id: PlayerId, val score: Int, val advances: Int)

    private data class Snapshot(val epoch: Int, val actor: PlayerId, val rivals: List<Rival>)

    private fun evaluate(
        configuration: TrainingConfiguration,
        seed: Int,
        seats: List<Competitor>,
    ): List<Map<String, Any>> {
        val bySeatAndEpoch = linkedMapOf<Pair<PlayerId, Int>, Snapshot>()
        val result =
            Simulation().play(
                configuration,
                seed,
                seats,
                collectCoverage = false,
            ) { state, action ->
                if (action.command is BoardCommand.Attack) {
                    val epoch = state.currentEpoch.number
                    bySeatAndEpoch.getOrPut(action.actor to epoch) {
                        val rivals =
                            ScoreView.from(state).mapNotNull { score ->
                                val total = score.total ?: return@mapNotNull null
                                if (score.player == action.actor) return@mapNotNull null
                                Rival(
                                    score.player,
                                    total,
                                    state.playerState(score.player).advances.owned.size,
                                )
                            }
                        Snapshot(epoch, action.actor, rivals)
                    }
                }
            }
        val scores = result.scores.associateBy(ScoreView::player)
        return bySeatAndEpoch.values.mapNotNull { sample ->
            val final =
                sample.rivals
                    .mapNotNull { rival ->
                        scores[rival.id]?.total?.let { rival.id to it }
                    }
                    .toMap()
            val highest = final.values.maxOrNull() ?: return@mapNotNull null
            val top = final.filterValues { it == highest }.keys
            val byScore = sample.rivals.maxOf(Rival::score)
            val byCount = sample.rivals.maxOf(Rival::advances)
            val scoreLeaders = sample.rivals.filter { it.score == byScore }.map(Rival::id)
            val countLeaders = sample.rivals.filter { it.advances == byCount }
            val tieBreak = countLeaders.maxOf(Rival::score)
            fun credit(ids: List<PlayerId>): Double = ids.count { it in top }.toDouble() / ids.size
            mapOf(
                "epoch" to sample.epoch,
                "actor" to sample.actor.value,
                "score" to credit(scoreLeaders),
                "advanceCount" to credit(countLeaders.map(Rival::id)),
                "countThenScore" to
                    credit(countLeaders.filter { it.score == tieBreak }.map(Rival::id)),
            )
        }
    }
}
