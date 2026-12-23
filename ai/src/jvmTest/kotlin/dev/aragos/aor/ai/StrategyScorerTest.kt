package dev.aragos.aor.ai

import com.google.common.truth.Truth.assertThat
import kotlin.test.Test

class StrategyScorerTest {
    private val scorer = StrategyScorer(threshold = 0.5, weights = mapOf("change" to 1.0))

    private fun option(command: String, change: Double, safe: Boolean = true) =
        StrategyOption(command, mapOf("change" to change), safe)

    @Test
    fun equalToThresholdRetainsBaseline() {
        val responses = scorer.responses(listOf(option("a", 1.0), option("b", 1.5)))

        assertThat(responses).isEmpty()
    }

    @Test
    fun equallyGoodAlternativesKeepTheFirstCommand() {
        val options = listOf(option("a", 0.0), option("b", 1.0), option("c", 1.0))

        val responses = scorer.responses(options)

        assertThat(responses).containsExactly("a", "b")
    }

    @Test
    fun anUnsafeAdvanceCannotReplaceTheIncumbent() {
        val options = listOf(option("a", 0.0), option("b", 1.0, safe = false))

        val responses = scorer.responses(options)

        assertThat(responses).isEmpty()
    }

    @Test
    fun anUnsafeBaselineCanBeReplaced() {
        val options = listOf(option("a", 0.0, safe = false), option("b", 1.0))

        val responses = scorer.responses(options)

        assertThat(responses).containsExactly("a", "b")
    }
}
