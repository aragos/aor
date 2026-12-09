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
                (size != null) == payout &&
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
) {
    init {
        require(
            operation in
                setOf(
                    AgreementOperation.JOIN,
                    AgreementOperation.DECLINE,
                    AgreementOperation.WITHDRAW,
                )
        ) {
            "An agreement response must join, decline or withdraw."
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
        val votes = mutableMapOf<PlayerId, AgreementOperation>()
        var previous = revision
        for (response in responses) {
            require(response.revision >= previous && invites(response.player)) {
                "Every response must come from an invited seat in chronological order."
            }
            val signed = votes.values.count { it == AgreementOperation.JOIN }
            val prior = votes[response.player]
            val allowed =
                if (response.operation == AgreementOperation.WITHDRAW) {
                    prior == AgreementOperation.JOIN && signed < allies
                } else {
                    prior == null
                }
            require(allowed) {
                "Each invitee can respond once and withdraw a signature before reaching quorum."
            }
            votes[response.player] = response.operation
            previous = response.revision
        }
    }

    fun invites(player: PlayerId): Boolean =
        player != proposer &&
            if (kind == AgreementKind.PAYOUT) player == target else player != target

    internal fun signatories(): List<PlayerId> =
        listOf(proposer) +
            responses
                .associate { it.player to it.operation }
                .filterValues { it == AgreementOperation.JOIN }
                .keys

    internal fun view(viewer: PlayerId?, remaining: List<PlayerId>): AgreementOfferView {
        val signers = signatories()
        return AgreementOfferView(
            id = id,
            revision = revision,
            turn = turn,
            windowId = windowId,
            proposer = proposer,
            kind = kind,
            target = target,
            size = size,
            allies = allies,
            scale = scale,
            responses = responses,
            signatories = signers,
            agreed = signers.size > allies,
            operations = operations(viewer, remaining),
        )
    }

    internal fun operations(
        player: PlayerId?,
        remaining: List<PlayerId>,
    ): List<AgreementOperation> {
        if (player == null || player !in remaining || !invites(player)) return emptyList()
        return when (responses.lastOrNull { it.player == player }?.operation) {
            null -> listOf(AgreementOperation.JOIN, AgreementOperation.DECLINE)
            AgreementOperation.JOIN ->
                listOf(AgreementOperation.WITHDRAW)
                    .takeIf {
                        signatories().size <= allies
                    }
                    .orEmpty()
            else -> emptyList()
        }
    }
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
    val allies: Int,
    val scale: PayoutScale?,
    val responses: List<AgreementResponse>,
    val signatories: List<PlayerId>,
    val agreed: Boolean,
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
