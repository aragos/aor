package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.PURCHASE_VERSION
import dev.aragos.aor.ai.STRATEGY_VERSION
import kotlin.test.Test

class StrategyQualificationTest {
    @Test
    fun ordinaryGamesUseExactlyTheFrozenSelection() {
        // The independent setup screen selected every zero-based ID from 0 through 227.
        val assigned =
            studyInventory().mapIndexedNotNull { index, (count, rules) ->
                index.takeIf {
                    StrategyQualification.controllerVersion(count, rules) == STRATEGY_VERSION
                }
            }

        assertThat(assigned).containsExactlyElementsIn(0 until 228)
    }

    @Test
    fun improvedPlaytestArmKeepsThePurchaseStudyController() {
        val version =
            StrategyQualification.controllerVersion(
                4,
                RuleOptions(map = MapRule.EUROPEAN),
                PlaytestVersion.IMPROVED,
            )

        assertThat(version).isEqualTo(PURCHASE_VERSION)
    }

    @Test
    fun incumbentPlaytestArmKeepsTheMarketBidController() {
        val version =
            StrategyQualification.controllerVersion(
                4,
                RuleOptions(map = MapRule.EUROPEAN),
                PlaytestVersion.INCUMBENT,
            )

        assertThat(version).isEqualTo(MARKET_BID_VERSION)
    }
}
