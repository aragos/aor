package dev.aragos.aor

enum class AgreementKind {
    PAYOUT,
    ATTACK,
}

enum class PayoutSize {
    LOW,
    MEDIUM,
    HIGH,
}

enum class AgreementOperation {
    PROPOSE_PAYOUT,
    PROPOSE_ATTACK,
    COUNTER,
    ACCEPT,
    JOIN,
    DECLINE,
    WITHDRAW,
    PREFERENCE,
}

/** Inclusive dollar endpoints observed for one nonempty band. */
data class PayoutRange(val min: Int, val max: Int) {
    init {
        require(min > 0 && max >= min) { "Payout endpoints must be positive and ordered." }
    }
}

/**
 * Frozen when a payout offer is posted. Missing bands in [ranges] had no positive quotes. A null
 * map preserves the open-ended thresholds of offers saved before ranges were recorded.
 */
data class PayoutScale(
    val mediumFrom: Int,
    val highFrom: Int,
    val ranges: Map<PayoutSize, PayoutRange>? = null,
) {
    init {
        require(mediumFrom > 0 && highFrom >= mediumFrom) {
            "Payout thresholds must be positive and ordered."
        }
        ranges?.forEach { (size, range) ->
            require(band(range.min) == size && band(range.max) == size) {
                "Payout endpoints must lie within the $size band."
            }
        }
    }

    fun sizeOf(amount: Int): PayoutSize? {
        if (amount <= 0) return null
        val size = band(amount)
        if (ranges == null) return size
        val range = ranges[size] ?: return null
        return size.takeIf { amount in range.min..range.max }
    }

    fun minimum(size: PayoutSize): Int? {
        if (ranges != null) return ranges[size]?.min
        val minimum =
            when (size) {
                PayoutSize.LOW -> 1
                PayoutSize.MEDIUM -> mediumFrom
                PayoutSize.HIGH -> highFrom
            }
        return minimum.takeIf { band(it) == size }
    }

    private fun band(amount: Int): PayoutSize =
        when {
            amount >= highFrom -> PayoutSize.HIGH
            amount >= mediumFrom -> PayoutSize.MEDIUM
            else -> PayoutSize.LOW
        }

    companion object {
        /**
         * Rank tied amounts by the midpoint of their occurrences in the table's positive quotes.
         */
        fun from(amounts: List<Int>): PayoutScale {
            val quotes = amounts.filter { it > 0 }.sorted()
            val positive = quotes.ifEmpty {
                CommodityData.definitions.map(CommodityDefinition::baseValue).sorted()
            }
            fun cutoff(third: Int): Int {
                var first = 0
                while (first < positive.size) {
                    val amount = positive[first]
                    var end = first + 1
                    while (end < positive.size && positive[end] == amount) {
                        end++
                    }
                    if (3L * (first + end) >= 2L * third * positive.size) return amount
                    first = end
                }
                return positive.last() + 1
            }
            val thresholds = PayoutScale(mediumFrom = cutoff(1), highFrom = cutoff(2))
            val ranges =
                quotes.groupBy(thresholds::band).mapValues { (_, values) ->
                    PayoutRange(min = values.first(), max = values.last())
                }
            return thresholds.copy(ranges = ranges)
        }
    }
}

data class AgreementResponse(
    val player: PlayerId,
    val operation: AgreementOperation,
    val revision: Int,
    val size: PayoutSize? = null,
) {
    init {
        require((size != null) == (operation == AgreementOperation.COUNTER)) {
            "Only a payout counteroffer carries a return payout size."
        }
        require(
            operation in
                setOf(
                    AgreementOperation.COUNTER,
                    AgreementOperation.ACCEPT,
                    AgreementOperation.JOIN,
                    AgreementOperation.DECLINE,
                    AgreementOperation.WITHDRAW,
                )
        ) {
            "An agreement response must counter, accept, join, decline or withdraw."
        }
        require(revision > 0) { "An agreement response must reference a committed game revision." }
    }
}

/** Public terms and the operations available to the viewing seat. Id is opaque to policy code. */
data class TableAgreementOffer<Id : Any>(
    val id: Id,
    val revision: Int,
    val turn: Int,
    val windowId: String,
    val proposer: PlayerId,
    val kind: AgreementKind,
    val target: PlayerId,
    val size: PayoutSize?,
    val returnSize: PayoutSize?,
    val allies: Int,
    val scale: PayoutScale?,
    val responses: List<AgreementResponse>,
    val signatories: List<PlayerId>,
    val agreed: Boolean,
    /** Seats whose replies can still bring this open proposal to agreement. */
    val pendingResponders: List<PlayerId>,
    val operations: List<AgreementOperation>,
)

data class AgreementAttackTarget(val target: PlayerId, val maxAllies: Int)

/** A phase-scoped projection. Only the viewing seat sees its personal preference and operations. */
data class TableAgreementsView<Id : Any>(
    val windowId: String?,
    val turn: Int?,
    val remainingPlayers: List<PlayerId>,
    val scale: PayoutScale?,
    val alwaysDecline: Boolean?,
    val payoutTargets: List<PlayerId>,
    val attackTargets: List<AgreementAttackTarget>,
    val offers: List<TableAgreementOffer<Id>>,
)

/** Public facts of one ordinary card play, available to the policy after a host restart. */
data class BotPlayedCard(
    val revision: Int,
    val payouts: Map<PlayerId, Int>,
    val target: PlayerId?,
)
