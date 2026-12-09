package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertFailsWith

class FeedbackStorageImportTest {
    private val database = PostgresFixture()
    private val directory = Files.createTempDirectory("aor-feedback-import-")
    private val source = FileFeedbackStore(directory)
    private val target = PostgresFeedbackStore(database.database)

    @AfterTest
    fun clean() {
        database.close()
        directory.toFile().deleteRecursively()
    }

    @Test
    fun preservesWaitingAndReviewedReportsWithTheirOriginalContents() {
        val reviewed = feedbackReportFixture()
        val waiting = feedbackReportFixture()
        source.submit(reviewed)
        source.submit(waiting)
        source.markReviewed(reviewed.summary.id)

        val imported = importFileStorage(directory, database.database)

        assertThat(imported.feedbackReports).isEqualTo(2)
        assertThat(target.list()).isEqualTo(source.list())
        for (id in listOf(reviewed.summary.id, waiting.summary.id)) {
            val expected = source.read(id)
            val actual = target.read(id)
            assertThat(actual.summary).isEqualTo(expected.summary)
            assertThat(actual.gameLog).isEqualTo(expected.gameLog)
            assertThat(actual.image).isEqualTo(expected.image)
        }
    }

    @Test
    fun preservesClaimLeaseAndStableEmailIdentityAcrossCutover() {
        source.submit(feedbackReportFixture())
        val claim =
            requireNotNull(source.claimNotification(now = 1000, leaseMillis = 5000)) {
                "The file queue must have a waiting notification."
            }

        importFileStorage(directory, database.database)

        assertThat(target.claimNotification(now = 5999, leaseMillis = 5000)).isNull()
        assertThat(target.claimNotification(now = 6000, leaseMillis = 5000)?.id).isEqualTo(claim.id)
    }

    @Test
    fun skipsResendingAnAlreadyDeliveredNotificationForUnreviewedReports() {
        source.submit(feedbackReportFixture())
        val claim =
            requireNotNull(source.claimNotification(now = 1000, leaseMillis = 5000)) {
                "The file queue must have a waiting notification."
            }
        source.completeNotification(claim)

        importFileStorage(directory, database.database)

        assertThat(target.claimNotification(now = 6000, leaseMillis = 5000)).isNull()
    }

    @Test
    fun missingReportPayloadRollsBackTheWholeImport() {
        FileAccountStore(directory.resolve("accounts.json")).register(AccountId("alice"), "Alice")
        source.submit(feedbackReportFixture())
        val missing = feedbackReportFixture()
        source.submit(missing)
        Files.delete(directory.resolve("feedback").resolve("${missing.summary.id}.json"))

        assertFailsWith<ServiceFailure> { importFileStorage(directory, database.database) }

        assertThat(database.accounts.all()).isEmpty()
        assertThat(target.list()).isEmpty()
    }

    @Test
    fun rejectsImportIntoAnOtherwiseEmptySchemaWithFeedback() {
        val existing = feedbackReportFixture()
        target.submit(existing)

        assertFailsWith<IllegalArgumentException> {
            importFileStorage(directory, database.database)
        }

        assertThat(target.list()).containsExactly(existing.summary)
    }
}
