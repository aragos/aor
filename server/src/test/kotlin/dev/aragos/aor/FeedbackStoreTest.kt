package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import kotlin.test.Test
import kotlin.test.assertFailsWith
import org.junit.Rule
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

/** Representative visible log and small binary attachment, including bytes outside ASCII. */
internal fun feedbackReportFixture(
    id: UUID = UUID.randomUUID(),
    createdAt: Long = 1000,
): FeedbackReport =
    FeedbackReport(
        summary =
            FeedbackSummary(
                id = id,
                gameId = "example-game",
                gameName = "Monday night",
                playerId = "p2",
                playerName = "Ada",
                revision = 12,
                createdAt = createdAt,
                message = "Can you explain the Milan preview?",
                hasImage = true,
                stage = "EXPANSION",
                turnNumber = 3,
                capital = "Venice",
            ),
        gameLog = json.createObjectNode().put("activity", "You bought three tokens."),
        image = byteArrayOf(0, 29, -15, 11),
    )

@RunWith(Parameterized::class)
class FeedbackStoreTest(private val postgres: Boolean) {
    companion object {
        @JvmStatic
        @Parameterized.Parameters(name = "postgres={0}")
        fun backends(): List<Array<Any>> = listOf(arrayOf<Any>(false), arrayOf<Any>(true))
    }

    @get:Rule val directory = TemporaryFolder()

    private fun withStore(block: (FeedbackStore, () -> FeedbackStore) -> Unit) {
        if (postgres) {
            PostgresFixture().use { fixture ->
                block(fixture.store.feedbackStore()) { fixture.reopened().store.feedbackStore() }
            }
        } else {
            val path = directory.root.toPath()
            block(FileFeedbackStore(path)) { FileFeedbackStore(path) }
        }
    }

    @Test
    fun reviewingSurvivesRestartAndPreservesSubmittedContents() = withStore { store, reopen ->
        val report = feedbackReportFixture()
        store.submit(report)
        store.markReviewed(report.summary.id)

        val saved = reopen().read(report.summary.id)
        assertThat(saved.summary).isEqualTo(report.summary.copy(reviewed = true))
        assertThat(saved.gameLog).isEqualTo(report.gameLog)
        assertThat(saved.image).isEqualTo(report.image)
    }

    @Test
    fun retryAfterReviewLeavesTheOriginalReportReviewed() = withStore { store, reopen ->
        val report = feedbackReportFixture()
        store.submit(report)
        store.markReviewed(report.summary.id)

        reopen().submit(report.copy(summary = report.summary.copy(createdAt = 5000)))

        assertThat(store.list()).containsExactly(report.summary.copy(reviewed = true))
        assertThat(store.waitingCount()).isEqualTo(0)
        assertThat(store.claimNotification(5000, 10)).isNull()
    }

    @Test
    fun operationIdCannotReplaceAnotherPlayersReport() = withStore { store, _ ->
        val report = feedbackReportFixture()
        store.submit(report)

        val failure =
            assertFailsWith<ServiceFailure> {
                store.submit(report.copy(summary = report.summary.copy(playerId = "p3")))
            }

        assertThat(failure.code).isEqualTo("FEEDBACK_ID_CONFLICT")
        assertThat(store.list()).containsExactly(report.summary)
    }

    @Test
    fun waitingPageCursorKeepsStableOrderAfterReviewAtEqualTimestamps() = withStore { store, _ ->
        val oldest = feedbackReportFixture(createdAt = 999)
        val newest = feedbackReportFixture(UUID.fromString("ffffffff-0000-4000-8000-000000000001"))
        val second = feedbackReportFixture(UUID.fromString("00000000-0000-4000-8000-000000000001"))
        listOf(second, oldest, newest).forEach(store::submit)
        val first = store.list(limit = 1, waitingOnly = true).single()
        store.markReviewed(first.id)

        val remaining = store.list(before = first.id, waitingOnly = true)

        assertThat(first).isEqualTo(newest.summary)
        assertThat(remaining).containsExactly(second.summary, oldest.summary).inOrder()
    }

    @Test
    fun furtherReportsInTheSameWaitingPeriodDoNotScheduleMail() = withStore { store, _ ->
        val first = feedbackReportFixture()
        store.submit(first)
        store.completeNotification(claim(store, 1000))

        store.submit(feedbackReportFixture())

        assertThat(store.waitingCount()).isEqualTo(2)
        assertThat(store.claimNotification(1010, 10)).isNull()
    }

    @Test
    fun firstReportAfterFinalReviewStartsANewDeliveryCycle() = withStore { store, _ ->
        val first = feedbackReportFixture()
        store.submit(first)
        val oldLease = claim(store, 1000)
        store.markReviewed(first.summary.id)
        val next = feedbackReportFixture()
        store.submit(next)

        store.completeNotification(oldLease)

        assertThat(claim(store, 1001).id).isEqualTo(next.summary.id)
        assertThat(store.waitingCount()).isEqualTo(1)
    }

    @Test
    fun expiredOwnerCannotDelayTheNextClaimAfterRestart() = withStore { store, reopen ->
        store.submit(feedbackReportFixture())
        val old = claim(store, 1000)
        val other = reopen()
        val current = claim(other, 1010)

        store.retryNotification(old, 10000)

        assertThat(claim(other, 1020).id).isEqualTo(current.id)
        assertThat(current.claim).isNotEqualTo(old.claim)
    }

    @Test
    fun simultaneousWorkersClaimOneDelivery() = withStore { store, reopen ->
        store.submit(feedbackReportFixture())
        val stores = listOf(store, if (postgres) reopen() else store)
        val start = CountDownLatch(1)
        val pool = Executors.newFixedThreadPool(2)
        val claims =
            try {
                val futures = stores.map { worker ->
                    pool.submit(
                        Callable {
                            start.await()
                            worker.claimNotification(1000, 10)
                        }
                    )
                }
                start.countDown()
                futures.map { it.get() }
            } finally {
                pool.shutdownNow()
            }

        assertThat(claims.filterNotNull()).hasSize(1)
    }

    private fun claim(store: FeedbackStore, now: Long): FeedbackNotification =
        checkNotNull(store.claimNotification(now, 10)) {
            "Expected an available feedback delivery."
        }
}

class FileFeedbackFailureTest {
    @get:Rule val directory = TemporaryFolder()

    @Test
    fun failedIndexPublicationRemovesTheUncommittedReportAndDelivery() {
        val path = directory.root.toPath()
        val store =
            FileFeedbackStore(path) { target, contents ->
                if (target.fileName.toString() == "index.json") error("Injected write failure.")
                AtomicGameWriter.write(target, contents)
            }
        val report = feedbackReportFixture()

        val failure = assertFailsWith<ServiceFailure> { store.submit(report) }

        assertThat(failure.code).isEqualTo("STORAGE_UNAVAILABLE")
        assertThat(store.waitingCount()).isEqualTo(0)
        assertThat(Files.exists(path.resolve("feedback/${report.summary.id}.json"))).isFalse()
        assertThat(store.claimNotification(1000, 10)).isNull()
    }
}
