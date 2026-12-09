package dev.aragos.aor

import java.util.UUID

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

/** Dollar thresholds inclusive of the lower endpoint, frozen when a payout offer is posted. */
data class PayoutScale(val mediumFrom: Int, val highFrom: Int) {
    init {
        require(mediumFrom > 0 && highFrom >= mediumFrom) {
            "Payout thresholds must be positive and ordered."
        }
    }

    fun sizeOf(amount: Int): PayoutSize? =
        when {
            amount <= 0 -> null
            amount >= highFrom -> PayoutSize.HIGH
            amount >= mediumFrom -> PayoutSize.MEDIUM
            else -> PayoutSize.LOW
        }

    companion object {
        /**
         * Rank tied amounts by the midpoint of their occurrences in the table's positive quotes.
         */
        fun from(amounts: List<Int>): PayoutScale {
            val positive =
                amounts
                    .filter { it > 0 }
                    .ifEmpty {
                        CommodityData.definitions.map(CommodityDefinition::baseValue)
                    }
                    .sorted()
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
            return PayoutScale(mediumFrom = cutoff(1), highFrom = cutoff(2))
        }
    }
}

/** Requests and bounded reconciliation receipts use the same canonical payload. */
data class AgreementRequest(
    val operationId: UUID,
    val expectedRevision: Int,
    val operation: AgreementOperation,
    val target: PlayerId? = null,
    val size: PayoutSize? = null,
    val allies: Int? = null,
    val offerId: UUID? = null,
    val alwaysDecline: Boolean? = null,
    val expectedAgreementVersion: Int? = null,
) {
    init {
        require(expectedRevision > 0 && (expectedAgreementVersion ?: 0) >= 0) {
            "Agreement write versions must reference a committed revision and nonnegative feed version."
        }
        val payout = operation == AgreementOperation.PROPOSE_PAYOUT
        val attack = operation == AgreementOperation.PROPOSE_ATTACK
        val preference = operation == AgreementOperation.PREFERENCE
        require(
            (target != null) == (payout || attack) &&
                (size != null) == (payout || operation == AgreementOperation.COUNTER) &&
                (allies != null) == attack &&
                (allies == null || allies in 1..2) &&
                (offerId != null) == !(payout || attack || preference) &&
                (alwaysDecline != null) == preference
        ) {
            "An agreement write must supply exactly the terms required for its operation."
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

/** Ordered public responses retain the original promises across play, reloads and rewinds. */
data class AgreementOffer(
    val id: UUID,
    val revision: Int,
    val windowId: String,
    val turn: Int,
    val proposer: PlayerId,
    val kind: AgreementKind,
    val target: PlayerId,
    val size: PayoutSize?,
    val allies: Int,
    val scale: PayoutScale?,
    val responses: List<AgreementResponse> = emptyList(),
) {
    init {
        require(revision > 0 && turn > 0 && windowId.isNotBlank() && proposer != target) {
            "An offer requires a game revision, phase window and distinct proposer and target."
        }
        val payout = kind == AgreementKind.PAYOUT
        require(
            (size != null) == payout &&
                (scale != null) == payout &&
                if (payout) allies == 1 else allies in 1..2
        ) {
            "A payout requires its size, scale and one partner; an attack requires one or two allies."
        }
        var previousRevision = revision
        for ((index, response) in responses.withIndex()) {
            require(response.revision >= previousRevision) {
                "Agreement responses must follow the proposal in chronological order."
            }
            val prior = responses.subList(0, index)
            // Saved payout favors from before counteroffers used a single recipient signature.
            val legacyJoin =
                payout &&
                    index == 0 &&
                    response.player == target &&
                    response.operation == AgreementOperation.JOIN
            require(legacyJoin || response.operation in repliesFor(response.player, prior)) {
                "The response must come from the seat authorized to answer these terms."
            }
            previousRevision = response.revision
        }
    }

    private fun repliesFor(
        player: PlayerId,
        prior: List<AgreementResponse>,
    ): List<AgreementOperation> {
        if (kind == AgreementKind.PAYOUT) {
            return when {
                prior.isEmpty() && player == target ->
                    listOf(AgreementOperation.COUNTER, AgreementOperation.DECLINE)
                prior.lastOrNull()?.operation == AgreementOperation.COUNTER && player == proposer ->
                    listOf(AgreementOperation.ACCEPT, AgreementOperation.DECLINE)
                else -> emptyList()
            }
        }
        if (player == proposer || player == target) return emptyList()
        return when (prior.lastOrNull { it.player == player }?.operation) {
            null -> listOf(AgreementOperation.JOIN, AgreementOperation.DECLINE)
            AgreementOperation.JOIN ->
                if (attackVolunteers(prior).size < allies) {
                    listOf(AgreementOperation.WITHDRAW)
                } else {
                    emptyList()
                }
            else -> emptyList()
        }
    }

    private fun attackVolunteers(prior: List<AgreementResponse>): Set<PlayerId> =
        prior
            .associate { it.player to it.operation }
            .filterValues { it == AgreementOperation.JOIN }
            .keys

    private fun signatories(): List<PlayerId> =
        when (kind) {
            AgreementKind.ATTACK -> listOf(proposer) + attackVolunteers(responses)
            AgreementKind.PAYOUT ->
                when (responses.lastOrNull()?.operation) {
                    AgreementOperation.ACCEPT,
                    AgreementOperation.JOIN -> listOf(proposer, target)
                    else -> emptyList()
                }
        }

    internal fun view(viewer: PlayerId?, responders: List<PlayerId>): AgreementOfferView {
        val signers = signatories()
        val agreed = signers.size > allies
        val pendingResponders =
            if (agreed) emptyList()
            else responders.filter { AgreementOperation.DECLINE in repliesFor(it, responses) }
        return AgreementOfferView(
            id = id,
            revision = revision,
            turn = turn,
            windowId = windowId,
            proposer = proposer,
            kind = kind,
            target = target,
            size = size,
            returnSize = responses.firstOrNull()?.size,
            allies = allies,
            scale = scale,
            responses = responses,
            signatories = signers,
            agreed = agreed,
            pendingResponders =
                if (
                    kind == AgreementKind.ATTACK && signers.size + pendingResponders.size <= allies
                ) {
                    emptyList()
                } else {
                    pendingResponders
                },
            operations = operations(viewer, responders),
        )
    }

    internal fun operations(
        player: PlayerId?,
        responders: List<PlayerId>,
    ): List<AgreementOperation> =
        if (player != null && player in responders) repliesFor(player, responses) else emptyList()
}

data class AgreementState(
    val offers: List<AgreementOffer> = emptyList(),
    val alwaysDecline: Set<PlayerId> = emptySet(),
    val receipts: Map<PlayerId, List<AgreementRequest>> = emptyMap(),
)

data class AgreementOfferView(
    val id: UUID,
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

data class AgreementsView(
    val windowId: String?,
    val turn: Int?,
    val remainingPlayers: List<PlayerId>,
    val scale: PayoutScale?,
    val alwaysDecline: Boolean?,
    val payoutTargets: List<PlayerId>,
    val attackTargets: List<AgreementAttackTarget>,
    val offers: List<AgreementOfferView>,
)
