package dev.aragos.aor

import com.fasterxml.jackson.databind.node.ObjectNode
import java.sql.Connection
import java.sql.ResultSet
import java.util.UUID

/** The locked queue row couples the first waiting report with its single delivery obligation. */
internal class PostgresFeedbackStore(private val database: PostgresDatabase) :
    DurableFeedbackStore() {
    override fun submit(report: FeedbackReport) {
        val id = report.summary.id
        require(!report.summary.reviewed) { "A new feedback report must await review." }
        database.write { connection ->
            changeDelivery(connection) { delivery ->
                val existing = findReport(connection, id)
                if (existing != null) {
                    existing.verifyRetry(report)
                    delivery
                } else {
                    val wasEmpty = !hasWaiting(connection)
                    insert(connection, report)
                    if (wasEmpty) FeedbackDelivery(id) else delivery
                }
            }
        }
    }

    override fun markReviewed(id: UUID) {
        database.write { connection ->
            changeDelivery(connection) { delivery ->
                connection
                    .prepareStatement("UPDATE feedback_reports SET reviewed = TRUE WHERE id = ?")
                    .use {
                        it.setObject(1, id)
                        if (it.executeUpdate() == 0) throw ServiceFailure(404, "FEEDBACK_NOT_FOUND")
                    }
                delivery?.takeIf { hasWaiting(connection) }
            }
        }
    }

    override fun read(id: UUID): FeedbackReport = database.read { connection ->
        findReport(connection, id) ?: throw ServiceFailure(404, "FEEDBACK_NOT_FOUND")
    }

    override fun list(before: UUID?, limit: Int, waitingOnly: Boolean): List<FeedbackSummary> =
        database.read { connection ->
            require(limit > 0) { "A feedback page requires a positive limit." }
            val filters = buildList {
                if (waitingOnly) add("NOT reviewed")
                if (before != null) add("(created_at, id) < (?, ?)")
            }
            val where = if (filters.isEmpty()) "" else filters.joinToString(" AND ", " WHERE ")
            connection
                .prepareStatement(
                    "SELECT summary, reviewed FROM feedback_reports" +
                        where +
                        " ORDER BY created_at DESC, id DESC LIMIT ?"
                )
                .use { statement ->
                    if (before != null) {
                        statement.setLong(1, createdAt(connection, before))
                        statement.setObject(2, before)
                    }
                    statement.setInt(if (before == null) 1 else 3, limit)
                    statement.executeQuery().use { rows ->
                        buildList {
                            while (rows.next()) {
                                add(summary(rows))
                            }
                        }
                    }
                }
        }

    private fun createdAt(connection: Connection, id: UUID): Long =
        connection.prepareStatement("SELECT created_at FROM feedback_reports WHERE id = ?").use {
            it.setObject(1, id)
            it.executeQuery().use { row ->
                if (!row.next()) throw ServiceFailure(404, "FEEDBACK_NOT_FOUND")
                row.getLong(1)
            }
        }

    override fun waitingCount(): Int = database.read { connection ->
        connection.createStatement().use { statement ->
            statement.executeQuery("SELECT count(*) FROM feedback_reports WHERE NOT reviewed").use {
                it.next()
                it.getInt(1)
            }
        }
    }

    private fun hasWaiting(connection: Connection): Boolean =
        connection.createStatement().use { statement ->
            statement
                .executeQuery("SELECT 1 FROM feedback_reports WHERE NOT reviewed LIMIT 1")
                .use {
                    it.next()
                }
        }

    private fun findReport(connection: Connection, id: UUID): FeedbackReport? =
        connection
            .prepareStatement(
                "SELECT summary, reviewed, game_log, image FROM feedback_reports WHERE id = ?"
            )
            .use {
                it.setObject(1, id)
                it.executeQuery().use { row ->
                    if (row.next()) {
                        FeedbackReport(
                            summary(row),
                            json.readTree(row.getString("game_log")),
                            row.getBytes("image"),
                        )
                    } else {
                        null
                    }
                }
            }

    private fun summary(row: ResultSet): FeedbackSummary =
        FeedbackSummary.decode(json.readTree(row.getString("summary")), row.getBoolean("reviewed"))

    private fun insert(connection: Connection, report: FeedbackReport) {
        val summary = report.summary
        val metadata = json.valueToTree<ObjectNode>(summary).apply { remove("reviewed") }
        connection
            .prepareStatement(
                """
                INSERT INTO feedback_reports (id, created_at, reviewed, summary, game_log, image)
                VALUES (?, ?, ?, ?::jsonb, ?::jsonb, ?)
                """
                    .trimIndent()
            )
            .use {
                it.setObject(1, summary.id)
                it.setLong(2, summary.createdAt)
                it.setBoolean(3, summary.reviewed)
                it.setString(4, metadata.toString())
                it.setString(5, report.gameLog.toString())
                it.setBytes(6, report.image)
                it.executeUpdate()
            }
    }

    override fun changeDelivery(
        transform: (FeedbackDelivery?) -> FeedbackDelivery?
    ): FeedbackDelivery? = database.write { connection -> changeDelivery(connection, transform) }

    private fun changeDelivery(
        connection: Connection,
        transform: (FeedbackDelivery?) -> FeedbackDelivery?,
    ): FeedbackDelivery? {
        val current =
            connection.createStatement().use { statement ->
                statement
                    .executeQuery("SELECT delivery FROM feedback_queue WHERE singleton FOR UPDATE")
                    .use {
                        check(it.next()) { "The singleton feedback queue is missing." }
                        FeedbackDelivery.decode(it.getString(1)?.let(json::readTree))
                    }
            }
        val next = transform(current)
        if (current != next) saveDelivery(connection, next)
        return next
    }

    private fun saveDelivery(connection: Connection, next: FeedbackDelivery?) {
        connection
            .prepareStatement("UPDATE feedback_queue SET delivery = ?::jsonb WHERE singleton")
            .use {
                it.setString(1, next?.let(json::writeValueAsString))
                it.executeUpdate()
            }
    }

    /** Offline import owns an exclusive lock and commits report bodies and queue state together. */
    internal fun importReport(report: FeedbackReport) = database.write { insert(it, report) }

    internal fun restoreDelivery(delivery: FeedbackDelivery?) = database.write {
        saveDelivery(it, delivery)
    }
}
