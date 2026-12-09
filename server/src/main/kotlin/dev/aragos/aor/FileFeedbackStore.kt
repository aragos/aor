package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import java.nio.file.Files
import java.nio.file.Path
import java.util.Base64
import java.util.UUID
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/**
 * Single-writer file backend. Atomic replacement of the inbox index publishes immutable payloads,
 * reviews and delivery transitions. Reading the index never loads game logs or images.
 */
internal class FileFeedbackStore(
    directory: Path,
    private val writer: GameWriter = AtomicGameWriter,
) : DurableFeedbackStore() {
    private val directory = directory.resolve("feedback")
    private val path = this.directory.resolve("index.json")
    private val lock = ReentrantLock()

    private data class Inbox(val reports: List<FeedbackSummary>, val delivery: FeedbackDelivery?)

    override fun submit(report: FeedbackReport): Unit = lock.withLock {
        val inbox = load()
        val summary = report.summary
        val existing = inbox.reports.find { it.id == summary.id }
        if (existing != null) {
            loadReport(existing).verifyRetry(report)
            return
        }
        require(!summary.reviewed) { "A new feedback report must await review." }
        val payload = mapOf("gameLog" to report.gameLog, "image" to report.image)
        val target = payloadPath(summary.id)
        write(target, payload)
        try {
            save(
                Inbox(
                    inbox.reports + summary,
                    if (inbox.reports.all(FeedbackSummary::reviewed)) {
                        FeedbackDelivery(summary.id)
                    } else {
                        inbox.delivery
                    },
                )
            )
        } catch (failure: Exception) {
            Files.deleteIfExists(target)
            throw failure
        }
    }

    override fun read(id: UUID): FeedbackReport = lock.withLock {
        loadReport(find(load(), id))
    }

    override fun list(before: UUID?, limit: Int, waitingOnly: Boolean): List<FeedbackSummary> =
        lock.withLock {
            require(limit > 0) { "A feedback page requires a positive limit." }
            val inbox = load()
            val cursor = before?.let { find(inbox, it) }
            inbox.reports
                .asSequence()
                .filter {
                    (!waitingOnly || !it.reviewed) &&
                        (cursor == null || newestFirst.compare(it, cursor) > 0)
                }
                .sortedWith(newestFirst)
                .take(limit)
                .toList()
        }

    override fun markReviewed(id: UUID): Unit = lock.withLock {
        val inbox = load()
        val current = find(inbox, id)
        if (current.reviewed) return
        val updated = inbox.reports.map { if (it.id == id) it.copy(reviewed = true) else it }
        save(Inbox(updated, inbox.delivery.takeUnless { updated.all(FeedbackSummary::reviewed) }))
    }

    override fun waitingCount(): Int = lock.withLock { load().reports.count { !it.reviewed } }

    internal fun pendingDelivery(): FeedbackDelivery? = lock.withLock { load().delivery }

    /** Visit each payload in the stopped file store while keeping only the index in memory. */
    internal fun forEachReport(consume: (FeedbackReport) -> Unit): Int = lock.withLock {
        val summaries = load().reports
        summaries.forEach { summary -> consume(loadReport(summary)) }
        summaries.size
    }

    override fun changeDelivery(
        transform: (FeedbackDelivery?) -> FeedbackDelivery?
    ): FeedbackDelivery? = lock.withLock {
        val inbox = load()
        val next = transform(inbox.delivery)
        if (next != inbox.delivery) save(inbox.copy(delivery = next))
        next
    }

    private fun find(inbox: Inbox, id: UUID): FeedbackSummary =
        inbox.reports.find { it.id == id } ?: throw ServiceFailure(404, "FEEDBACK_NOT_FOUND")

    private fun payloadPath(id: UUID): Path = directory.resolve("$id.json")

    private fun loadReport(summary: FeedbackSummary): FeedbackReport = storage {
        val payload = json.readTree(Files.readString(payloadPath(summary.id)))
        val image =
            payload
                .field("image")
                .takeUnless(JsonNode::isNull)
                ?.string()
                ?.let(Base64.getDecoder()::decode)
        FeedbackReport(summary, payload.field("gameLog"), image)
    }

    private fun load(): Inbox = storage {
        if (Files.notExists(path)) return@storage Inbox(emptyList(), null)
        val root = json.readTree(Files.readString(path))
        Inbox(
            root.field("reports").array().map {
                FeedbackSummary.decode(it, it.field("reviewed").boolean())
            },
            FeedbackDelivery.decode(root.field("delivery")),
        )
    }

    private fun save(inbox: Inbox) = write(path, inbox)

    private fun write(target: Path, value: Any) = storage {
        writer.write(target, json.writeValueAsString(value))
    }

    private inline fun <T> storage(block: () -> T): T =
        try {
            block()
        } catch (_: Exception) {
            throw ServiceFailure(503, "STORAGE_UNAVAILABLE")
        }

    companion object {
        /** Compare UUIDs by unsigned bytes to match PostgreSQL's ordering. */
        private val newestFirst =
            compareByDescending<FeedbackSummary> { it.createdAt }
                .thenByDescending { it.id.toString() }
    }
}
