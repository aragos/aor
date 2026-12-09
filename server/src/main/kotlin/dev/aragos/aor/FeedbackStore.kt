package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import java.util.UUID

/** Player-visible labels at report time. [createdAt] is server UTC epoch milliseconds. */
data class FeedbackSummary(
    val id: UUID,
    val gameId: String,
    val gameName: String,
    val playerId: String,
    val playerName: String,
    val revision: Int,
    val createdAt: Long,
    val message: String,
    val hasImage: Boolean,
    val stage: String,
    val capital: String? = null,
    val turnNumber: Int? = null,
    val reviewed: Boolean = false,
) {
    companion object {
        internal fun decode(node: JsonNode, reviewed: Boolean): FeedbackSummary =
            FeedbackSummary(
                id = UUID.fromString(node.field("id").string()),
                gameId = node.field("gameId").string(),
                gameName = node.field("gameName").string(),
                playerId = node.field("playerId").string(),
                playerName = node.field("playerName").string(),
                revision = node.field("revision").integer(),
                createdAt = node.field("createdAt").longInteger(),
                message = node.field("message").string(),
                hasImage = node.field("hasImage").boolean(),
                stage = node.field("stage").string(),
                capital = node["capital"]?.takeUnless(JsonNode::isNull)?.string(),
                turnNumber = node["turnNumber"]?.takeUnless(JsonNode::isNull)?.integer(),
                reviewed = reviewed,
            )
    }
}

/** Immutable feedback content. The optional image contains only the approved PNG crop. */
data class FeedbackReport(
    val summary: FeedbackSummary,
    val gameLog: JsonNode,
    val image: ByteArray?,
) {
    init {
        require(summary.hasImage == (image != null)) {
            "The feedback attachment must match its summary."
        }
    }

    /**
     * An uncertain client write may be retried even after another admin has reviewed the report.
     */
    internal fun verifyRetry(incoming: FeedbackReport) {
        val other = incoming.summary
        if (
            summary.gameId != other.gameId ||
                summary.playerId != other.playerId ||
                summary.revision != other.revision ||
                summary.message != other.message ||
                !image.contentEquals(incoming.image)
        ) {
            throw ServiceFailure(409, "FEEDBACK_ID_CONFLICT")
        }
    }
}

/** Stable queue-cycle identity for delivery deduplication, and unique owner of this send lease. */
data class FeedbackNotification(val id: UUID, val claim: UUID)

interface FeedbackStore {
    fun submit(report: FeedbackReport)

    fun read(id: UUID): FeedbackReport

    /** Newest first, using the (creation time, id) of [before] as an exclusive cursor. */
    fun list(
        before: UUID? = null,
        limit: Int = 50,
        waitingOnly: Boolean = false,
    ): List<FeedbackSummary>

    fun waitingCount(): Int

    fun markReviewed(id: UUID)

    fun claimNotification(now: Long, leaseMillis: Long): FeedbackNotification?

    fun completeNotification(notification: FeedbackNotification)

    fun retryNotification(notification: FeedbackNotification, retryAt: Long)
}

internal fun GameStore.feedbackStore(): FeedbackStore =
    when (this) {
        is FileGameStore -> FileFeedbackStore(directory)
        is PostgresGameStore -> PostgresFeedbackStore(database)
        else -> error("The selected game store requires a feedback repository.")
    }

/**
 * A new cycle is immediately available. All times, including lease expiry, are epoch milliseconds.
 */
internal data class FeedbackDelivery(
    val id: UUID,
    val claim: UUID? = null,
    val availableAt: Long = 0,
) {
    fun ownedBy(notification: FeedbackNotification): Boolean =
        id == notification.id && claim == notification.claim

    companion object {
        fun decode(node: JsonNode?): FeedbackDelivery? =
            node?.takeUnless(JsonNode::isNull)?.let {
                FeedbackDelivery(
                    id = UUID.fromString(it.field("id").string()),
                    claim =
                        it["claim"]?.takeUnless(JsonNode::isNull)?.string()?.let(UUID::fromString),
                    availableAt = it.field("availableAt").longInteger(),
                )
            }
    }
}

internal abstract class DurableFeedbackStore : FeedbackStore {
    /** The same storage lock serializes delivery, zero-to-one submission and final review. */
    protected abstract fun changeDelivery(
        transform: (FeedbackDelivery?) -> FeedbackDelivery?
    ): FeedbackDelivery?

    final override fun claimNotification(now: Long, leaseMillis: Long): FeedbackNotification? {
        require(leaseMillis > 0) { "A feedback delivery lease must have a positive duration." }
        val claim = UUID.randomUUID()
        val delivery = changeDelivery { current ->
            if (current != null && current.availableAt <= now) {
                current.copy(claim = claim, availableAt = Math.addExact(now, leaseMillis))
            } else {
                current
            }
        }
        return delivery?.takeIf { it.claim == claim }?.let { FeedbackNotification(it.id, claim) }
    }

    final override fun completeNotification(notification: FeedbackNotification) {
        changeDelivery { it?.takeUnless { pending -> pending.ownedBy(notification) } }
    }

    final override fun retryNotification(notification: FeedbackNotification, retryAt: Long) {
        changeDelivery {
            if (it != null && it.ownedBy(notification)) {
                it.copy(claim = null, availableAt = retryAt)
            } else {
                it
            }
        }
    }
}
