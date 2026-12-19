package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.CARD_SURPLUS_VERSION
import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.PURCHASE_VERSION
import dev.aragos.aor.ai.QUALIFIED_OPENING_AND_PATRONAGE_VERSION
import kotlin.test.Test

class PurchaseQualificationTest {
    @Test
    fun newGamesMatchTheExactThreeAndFourPlayerSelection() {
        val assigned =
            studyInventory().mapIndexedNotNull { index, (count, rules) ->
                index.takeIf {
                    PurchaseQualification.controllerVersion(count, rules) == PURCHASE_VERSION
                }
            }

        // Zero-based selection.json IDs from the independent December 18 purchase evaluation.
        // The five-player group failed its final evaluation despite five screened setups.
        assertThat(assigned)
            .containsExactly(
                1,
                2,
                3,
                4,
                5,
                6,
                7,
                10,
                13,
                16,
                18,
                22,
                26,
                27,
                28,
                30,
                31,
                32,
                33,
                34,
                35,
                36,
                37,
                38,
                40,
                42,
                43,
                44,
                46,
                47,
                50,
                51,
                55,
                56,
                57,
                58,
                61,
                62,
                63,
                64,
                65,
                68,
                69,
                70,
                71,
                73,
                74,
                75,
                76,
                79,
                80,
                81,
                85,
                86,
                87,
                89,
                90,
                93,
                94,
                95,
                96,
                97,
                100,
                101,
                102,
                103,
                104,
                105,
                107,
                108,
                109,
                110,
                111,
                112,
                113,
                116,
                117,
                118,
                119,
                120,
                121,
                122,
                123,
            )
    }

    @Test
    fun controlArmRespectsTheIncumbentMarketBidSelection() {
        val incumbent =
            PurchaseQualification.controllerVersion(
                4,
                RuleOptions(map = MapRule.EUROPEAN),
                incumbent = true,
            )

        assertThat(incumbent).isEqualTo(MARKET_BID_VERSION)
    }

    @Test
    fun controlArmKeepsTheOriginalControllerOutsideMarketBidQualification() {
        val incumbent = PurchaseQualification.controllerVersion(4, RuleOptions(), incumbent = true)

        assertThat(incumbent).isEqualTo(QUALIFIED_OPENING_AND_PATRONAGE_VERSION)
    }

    @Test
    fun sixPlayerEuropeanGameRetainsItsOptionalCardPolicy() {
        val version =
            PurchaseQualification.controllerVersion(6, RuleOptions(map = MapRule.EUROPEAN))

        assertThat(version).isEqualTo(CARD_SURPLUS_VERSION)
    }

    /** Reproduce the study's cell order over public setups before applying any policy routing. */
    private fun studyInventory(): List<Pair<Int, RuleOptions>> {
        val switches = listOf(false, true)
        val rules =
            MapRule.entries
                .sortedBy(MapRule::commandValue)
                .map { RuleOptions(map = it) }
                .flatMap { setup -> switches.map { setup.copy(drawThreeKeepTwo = it) } }
                .flatMap { setup -> switches.map { setup.copy(deckModification = it) } }
                .flatMap { setup ->
                    InitialCardRule.entries.sortedBy(InitialCardRule::commandValue).map {
                        setup.copy(initialCard = it)
                    }
                }
                .flatMap { setup -> switches.map { setup.copy(immediateMasterArtDiscard = it) } }
        return (3..6).flatMap { count ->
            rules.filter { it.supportsInitialDeal(count) }.map { count to it }
        }
    }
}
