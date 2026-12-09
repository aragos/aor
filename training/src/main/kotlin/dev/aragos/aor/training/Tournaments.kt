package dev.aragos.aor.training

import dev.aragos.aor.AdvanceData
import dev.aragos.aor.FinalAdvanceGuard
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotModel
import dev.aragos.aor.ai.BotModels
import java.util.concurrent.Callable
import java.util.concurrent.ExecutorCompletionService
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.sqrt
import kotlin.random.Random

/** A confidence interval over paired games, with the controlled seat rotated across seeds. */
data class ModelComparison(
    val pairs: Int,
    val rewardDifference: Double,
    val lower95: Double,
    val upper95: Double,
    val candidateWinShare: Double,
    val incumbentWinShare: Double,
    val winEffect: PairedEffect,
    val advanceCompletionEffect: PairedEffect,
)

/** Mean candidate-minus-incumbent outcome and its paired 95% interval. */
data class PairedEffect(val mean: Double, val lower95: Double, val upper95: Double)

/** Matched held-out games grouped by the setup dimensions needed for interpreting transfer. */
data class MatrixModelComparison(
    val byPlayerCount: Map<Int, ModelComparison>,
    val byDrawThreeKeepTwo: Map<Boolean, ModelComparison>,
    val byConfiguration: Map<String, ModelComparison>,
)

private data class PairResult(
    val configuration: TrainingConfiguration,
    val difference: Double,
    val candidateWins: Double,
    val incumbentWins: Double,
    val completeAdvancesDifference: Double,
)

/**
 * Bounded offline game workers. Reserve two of the permitted CPU slots for GC and coordination.
 * [deadlineNanos] is checked both between jobs and at every simulated player decision.
 */
class Tournaments(val workers: Int, val deadlineNanos: Long) : AutoCloseable {
    init {
        val machineCpus =
            System.getenv("AOR_TRAINING_MACHINE_CPUS")?.toIntOrNull()
                ?: Runtime.getRuntime().availableProcessors()
        val maxWorkers = ((machineCpus * 0.8).toInt() - 2).coerceAtLeast(1)
        require(workers in 1..maxWorkers) {
            "Use 1–$maxWorkers training workers to stay within 80% of $machineCpus CPUs."
        }
    }

    private val executor = Executors.newFixedThreadPool(workers)

    fun <T> run(jobs: List<() -> T>, completed: (T) -> Unit = {}): List<T> {
        check(System.nanoTime() < deadlineNanos) { "The training deadline has elapsed." }
        val completion = ExecutorCompletionService<T>(executor)
        val futures = jobs.map { job -> completion.submit(Callable { job() }) }
        return try {
            buildList {
                repeat(jobs.size) {
                    val remaining = (deadlineNanos - System.nanoTime()).coerceAtLeast(0)
                    val future =
                        checkNotNull(completion.poll(remaining, TimeUnit.NANOSECONDS)) {
                            "The training deadline elapsed before this batch completed."
                        }
                    val result = future.get()
                    completed(result)
                    add(result)
                }
            }
        } catch (failure: Exception) {
            futures.forEach { it.cancel(true) }
            throw failure
        }
    }

    fun sweep(
        configurations: List<TrainingConfiguration>,
        seedsPerConfiguration: Int,
        seedOffset: Int,
        model: BotModel,
        difficulty: BotDifficulty,
        skip: (TrainingConfiguration, Int) -> Boolean = { _, _ -> false },
        completed: (SimulatedGame) -> Unit,
    ): List<SimulatedGame> =
        run(
            configurations.flatMapIndexed { index, configuration ->
                (0 until seedsPerConfiguration).mapNotNull { repetition ->
                    val seed = seedOffset + index * 104729 + repetition * 8191
                    if (skip(configuration, seed)) return@mapNotNull null
                    {
                        Simulation()
                            .play(
                                configuration = configuration,
                                seed = seed,
                                competitors =
                                    List(configuration.playerCount) {
                                        Competitor(model, difficulty)
                                    },
                                deadlineNanos = deadlineNanos,
                            )
                    }
                }
            },
            completed,
        )

    fun compare(
        candidate: BotModel,
        incumbent: BotModel,
        configurations: List<TrainingConfiguration>,
        seedsPerConfiguration: Int,
        seedOffset: Int,
        opponentPool: List<BotModel> = listOf(BotModels.default, incumbent),
        heldOut: Boolean = false,
        opponentDifficulty: BotDifficulty? = null,
        reportMatrix: ((MatrixModelComparison) -> Unit)? = null,
        candidateFinishGuard: FinalAdvanceGuard? = null,
        completed: (SimulatedGame) -> Unit = {},
    ): ModelComparison {
        require(opponentPool.isNotEmpty()) { "A tournament requires an opponent population." }
        val pairs =
            run(
                configurations.flatMapIndexed { index, configuration ->
                    (0 until seedsPerConfiguration).map { repetition ->
                        {
                            val seed = tournamentSeed(seedOffset, index, repetition, heldOut)
                            val controlledSeat = (index + repetition) % configuration.playerCount
                            val opponents =
                                List(configuration.playerCount) { seat ->
                                    Competitor(
                                        opponentPool[
                                            (index + repetition + seat) % opponentPool.size],
                                        opponentDifficulty
                                            ?: if ((index + seat) % 3 == 0) BotDifficulty.HARD
                                            else BotDifficulty.NORMAL,
                                    )
                                }
                            fun play(model: BotModel, guard: FinalAdvanceGuard?): SimulatedGame =
                                Simulation()
                                    .play(
                                        configuration = configuration,
                                        seed = seed,
                                        competitors =
                                            opponents.mapIndexed { seat, opponent ->
                                                if (seat == controlledSeat)
                                                    Competitor(model, BotDifficulty.HARD)
                                                else opponent
                                            },
                                        deadlineNanos = deadlineNanos,
                                        finalAdvanceGuards =
                                            guard?.let { mapOf(controlledSeat to it) }.orEmpty(),
                                    )
                            val candidateGame = play(candidate, candidateFinishGuard)
                            val incumbentGame = play(incumbent, null)
                            synchronized(completed) {
                                completed(candidateGame)
                                completed(incumbentGame)
                            }
                            PairResult(
                                configuration,
                                candidateGame.reward(controlledSeat) -
                                    incumbentGame.reward(controlledSeat),
                                candidateGame.winShare(controlledSeat),
                                incumbentGame.winShare(controlledSeat),
                                candidateGame.fullAdvanceSet(controlledSeat) -
                                    incumbentGame.fullAdvanceSet(controlledSeat),
                            )
                        }
                    }
                }
            )
        reportMatrix?.invoke(
            MatrixModelComparison(
                byPlayerCount =
                    pairs
                        .groupBy { it.configuration.playerCount }
                        .toSortedMap()
                        .mapValues {
                            summarize(it.value)
                        },
                byDrawThreeKeepTwo =
                    pairs
                        .groupBy { it.configuration.rules.drawThreeKeepTwo }
                        .toSortedMap()
                        .mapValues { summarize(it.value) },
                byConfiguration =
                    pairs
                        .groupBy { it.configuration.id }
                        .toSortedMap()
                        .mapValues {
                            summarize(it.value)
                        },
            )
        )
        return summarize(pairs)
    }

    override fun close() {
        executor.shutdownNow()
        executor.awaitTermination(30, TimeUnit.SECONDS)
    }
}

private fun summarize(pairs: List<PairResult>): ModelComparison {
    val reward = pairedEffect(pairs.map(PairResult::difference))
    return ModelComparison(
        pairs = pairs.size,
        rewardDifference = reward.mean,
        lower95 = reward.lower95,
        upper95 = reward.upper95,
        candidateWinShare = pairs.map(PairResult::candidateWins).average(),
        incumbentWinShare = pairs.map(PairResult::incumbentWins).average(),
        winEffect = pairedEffect(pairs.map { it.candidateWins - it.incumbentWins }),
        advanceCompletionEffect = pairedEffect(pairs.map(PairResult::completeAdvancesDifference)),
    )
}

internal fun pairedEffect(values: List<Double>): PairedEffect {
    val mean = values.average()
    val variance =
        if (values.size <= 1) 0.0
        else {
            values.sumOf { (it - mean) * (it - mean) } / (values.size - 1)
        }
    val margin = 1.96 * sqrt(variance / values.size)
    return PairedEffect(mean, mean - margin, mean + margin)
}

private val ALL_ADVANCE_POINTS = AdvanceData.definitions.sumOf { it.cost }

private fun SimulatedGame.fullAdvanceSet(seat: Int): Double =
    if (scores[seat].advancePoints == ALL_ADVANCE_POINTS) 1.0 else 0.0

/** Reserve a disjoint positive seed range for final evaluation, including after integer wrap. */
internal fun tournamentSeed(offset: Int, index: Int, repetition: Int, heldOut: Boolean): Int {
    val lowBits = (offset + index * 104729 + repetition * 8191) and 0x3fffffff
    return if (heldOut) lowBits or 0x40000000 else lowBits
}

/**
 * Population-based parameter exploration preserves the rules and observation boundary. Parameter
 * proposals include count/variant interactions found during the coverage sweep, initially zero.
 */
object ModelExploration {
    fun propose(
        incumbent: BotModel,
        features: Set<String>,
        random: Random,
        scale: Double,
    ): BotModel {
        require(scale > 0.0 && scale.isFinite()) { "Mutation scale must be finite and positive." }
        val featurePool =
            (features + incumbent.weights.keys).filterNot { it.endsWith("chaos") }.sorted()
        val selected = featurePool.shuffled(random).take(maxOf(4, featurePool.size / 12)).toSet()
        val weights =
            (incumbent.weights.keys + selected).associateWith { feature ->
                val prior = incumbent.weights[feature] ?: 0.0
                if (feature !in selected) {
                    prior
                } else {
                    val baseFeature = feature.substringAfterLast('.')
                    val magnitude =
                        kotlin.math
                            .abs(BotModels.default.weights[baseFeature] ?: 1.0)
                            .coerceIn(0.05, 20.0)
                    val delta =
                        (random.nextDouble() + random.nextDouble() + random.nextDouble() - 1.5)
                    (prior + delta * magnitude * scale).coerceIn(-100.0, 100.0)
                }
            }
        return BotModel(weights = weights)
    }
}
