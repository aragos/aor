package dev.aragos.aor.ai

import dev.aragos.aor.GameView

/** Adjust the predecessor's choice using only information available to the acting seat. */
object StrategyPolicy {
    /**
     * [publicDiscards] contains physical card IDs revealed by play or Master Art discard. Unlisted
     * commands retain the predecessor's choice.
     */
    fun responses(
        observation: BotObservation,
        view: GameView,
        publicDiscards: Set<String>,
    ): Map<String, String> {
        val policy =
            checkNotNull(strategyModels[view.players.size]) {
                "Missing strategy model for ${view.players.size} players."
            }
        return when (observation.decision) {
            "buy-tokens" -> policy.bid.responses(strategyBids(observation, view))
            "purchase-advances" ->
                policy.purchase.responses(strategyPurchases(observation, view, publicDiscards))
            "play-cards" ->
                policy.commodity?.responses(strategyCommodities(observation, view)) ?: emptyMap()
            else -> emptyMap()
        }
    }
}

internal class StrategyModels(
    val bid: StrategyScorer,
    val purchase: StrategyScorer,
    val commodity: StrategyScorer? = null,
)

/** Unsafe offers can be baselines, never replacements. */
internal class StrategyOption(
    val command: String,
    val features: Map<String, Double>,
    val safe: Boolean = true,
)

/** Compare differences in the same lexical feature order and precision as the frozen evaluator. */
internal class StrategyScorer(private val threshold: Double, weights: Map<String, Double>) {
    private val keys = weights.keys.sorted()
    private val coefficients =
        DoubleArray(keys.size) { index ->
            checkNotNull(weights[keys[index]]) { "Missing coefficient for ${keys[index]}." }
        }

    /**
     * [options] arrive in canonical command order. The first strictly better alternative wins ties.
     */
    fun responses(options: List<StrategyOption>): Map<String, String> {
        if (options.size < 2) return emptyMap()
        val vectors = options.map { option ->
            DoubleArray(keys.size) { index -> option.features[keys[index]] ?: 0.0 }
        }
        return buildMap {
            for ((index, baseline) in options.withIndex()) {
                var best = threshold
                for ((other, candidate) in options.withIndex()) {
                    if (index == other || !candidate.safe) continue
                    val gain = gain(vectors[other], vectors[index])
                    if (gain > best) {
                        best = gain
                        put(baseline.command, candidate.command)
                    }
                }
            }
        }
    }

    private fun gain(option: DoubleArray, baseline: DoubleArray): Double {
        var difference = 0.0
        for (index in coefficients.indices) {
            difference += coefficients[index] * (option[index] - baseline[index])
        }
        check(difference.isFinite()) { "The predicted strategy gain must be finite." }
        return difference
    }
}
