package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import com.google.common.truth.Truth.assertThat
import kotlin.test.Test
import kotlin.test.assertFailsWith

class StrategyRefereeTest {
    private val seed = 731
    private val first = PlayerId("p1")
    private val second = PlayerId("p2")
    private val bids =
        mapOf(
            first to "bid-capital 7",
            second to "bid-capital 7",
            PlayerId("p3") to "bid-capital 7",
        )

    private fun opening() =
        StrategyTable.create(
            json.valueToTree(
                mapOf("players" to 3, "seed" to seed, "options" to emptyMap<String, String>())
            )
        )

    @Test
    fun sealedCommandPreservesTheOtherSeatsEntirePacket() {
        val (table, _) = opening()
        val before = json.valueToTree<JsonNode>(table.position(second, false))

        table.submit(mapOf(first to "bid-capital 7"))

        assertThat(json.valueToTree<JsonNode>(table.position(second, false))).isEqualTo(before)
    }

    @Test
    fun seatHistoryMasksTheOpponentsOpeningCard() {
        val (table, _) = opening()

        val packet = json.valueToTree<JsonNode>(table.position(second, false))

        val history = packet["recentHistory"].map(JsonNode::textValue)
        assertThat(history.single { it.startsWith("!draw p1 ") }).endsWith("<hidden>")
        assertThat(history.single { it.startsWith("!draw p2 ") }).doesNotContain("<hidden>")
        assertThat(packet["view"]["hand"].size()).isEqualTo(1)
        assertThat(packet.has("seed")).isFalse()
    }

    @Test
    fun rejectedBatchPreservesTheDecisionBoundary() {
        val (table, _) = opening()
        val before = table.frame()

        assertFailsWith<RuleViolation> { table.submit(bids + (second to "bid-capital 99")) }

        assertThat(table.frame()).isEqualTo(before)
    }

    @Test
    fun resumedHardSeatSelectsItsRecordedController() {
        val (table, _) = opening()
        val previous = "aor-hard-2026-11-21-1"

        val work = table.hard(second, previous)

        assertThat(work.policyVersion).isEqualTo(previous)
    }

    @Test
    fun replayedPrefixProducesIdenticalTieOutcomes() {
        val (table, initial) = opening()
        val restored =
            StrategyTable.restore(json.valueToTree(table.creation(initial) + ("seed" to seed)))

        val continuation = restored.submit(bids)

        assertThat(continuation).containsExactlyElementsIn(table.submit(bids)).inOrder()
        assertThat(continuation.any { it.startsWith("!roll") }).isTrue()
    }
}
