package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import com.sun.net.httpserver.HttpServer
import java.io.IOException
import java.net.InetSocketAddress
import java.net.URI
import java.util.UUID
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import kotlin.test.Test
import kotlin.test.assertFailsWith
import org.junit.Rule
import org.junit.rules.TemporaryFolder

class FeedbackNotificationsTest {
    @get:Rule val directory = TemporaryFolder()

    private val environment =
        mapOf(
            "AOR_FEEDBACK_EMAIL_FROM" to "app@example.org",
            "AOR_FEEDBACK_EMAIL_TO" to "admin@example.org",
            "AOR_FEEDBACK_RESEND_API_KEY" to "test-key",
            "RENDER_EXTERNAL_URL" to "https://game.example.org",
        )

    @Test
    fun anUnconfiguredServerKeepsEmailDisabled() {
        assertThat(FeedbackMailSettings.fromEnvironment(emptyMap())).isNull()
    }

    @Test
    fun theCustomDomainOverridesTheProviderOriginInInboxLinks() {
        val settings =
            configured(environment + ("AOR_PUBLIC_ORIGIN" to "https://play.example.org/"))

        assertThat(settings.inbox).isEqualTo(URI("https://play.example.org/play?feedback=1"))
    }

    @Test
    fun anOriginWithCredentialsIsRejectedWithoutExposingItsValue() {
        val failure =
            assertFailsWith<IllegalArgumentException> {
                configured(
                    environment + ("AOR_PUBLIC_ORIGIN" to "https://secret@play.example.org/")
                )
            }

        assertThat(failure).hasMessageThat().doesNotContain("secret")
    }

    @Test
    fun providerReceivesOnlyAnInboxAlertWithTheStableQueueKey() {
        val id = UUID.randomUUID()
        val received = CompletableFuture<ReceivedEmail>()
        withMailEndpoint(200, received) { endpoint ->
            FeedbackMailer(configured(), endpoint).send(id)
        }

        val request = received.get(1, TimeUnit.SECONDS)
        val message = json.readTree(request.body)
        assertThat(request.authorization).isEqualTo("Bearer test-key")
        assertThat(request.key).isEqualTo("feedback/$id")
        assertThat(message.fieldNames().asSequence().toList())
            .containsExactly("from", "to", "subject", "text")
        assertThat(message["from"].asText()).isEqualTo("app@example.org")
        assertThat(message["to"].single().asText()).isEqualTo("admin@example.org")
        assertThat(message["text"].asText())
            .isEqualTo(
                "Player feedback is ready for review. Sign in to the administrator inbox:\n\n" +
                    "https://game.example.org/play?feedback=1"
            )
    }

    @Test
    fun providerRejectionsExposeTheStatusWithoutTheResponseBody() {
        val failure =
            assertFailsWith<IOException> {
                withMailEndpoint(429, CompletableFuture()) { endpoint ->
                    FeedbackMailer(configured(), endpoint).send(UUID.randomUUID())
                }
            }

        assertThat(failure).hasMessageThat().contains("429")
    }

    @Test
    fun anUncertainDeliveryRetriesWithTheSameKeyAfterRestart() {
        val files = FileGameStore(directory.root.toPath())
        val store = files.feedbackStore()
        store.submit(feedbackReportFixture())
        val attempted = mutableListOf<UUID>()
        val send: (UUID) -> Unit = { id ->
            attempted.add(id)
            throw IOException("No acknowledgement")
        }
        assertFailsWith<IOException> { deliverFeedbackNotification(store, send) { 1_000 } }

        val restarted = files.feedbackStore()
        deliverFeedbackNotification(restarted, { error("Retry ran before the scheduled time.") }) {
            60_999
        }
        deliverFeedbackNotification(restarted, { attempted.add(it) }) { 61_000 }
        deliverFeedbackNotification(restarted, { error("Delivered notification was resent.") }) {
            121_000
        }

        assertThat(attempted).hasSize(2)
        assertThat(attempted.toSet()).hasSize(1)
    }

    private fun configured(values: Map<String, String> = environment): FeedbackMailSettings =
        checkNotNull(FeedbackMailSettings.fromEnvironment(values)) {
            "The test fixture must enable feedback email."
        }

    private data class ReceivedEmail(val authorization: String, val key: String, val body: String)

    private fun withMailEndpoint(
        status: Int,
        received: CompletableFuture<ReceivedEmail>,
        action: (URI) -> Unit,
    ) {
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/emails") { exchange ->
            exchange.use {
                received.complete(
                    ReceivedEmail(
                        exchange.requestHeaders.getFirst("Authorization"),
                        exchange.requestHeaders.getFirst("Idempotency-Key"),
                        exchange.requestBody.bufferedReader().readText(),
                    )
                )
                exchange.sendResponseHeaders(status, -1)
            }
        }
        server.start()
        try {
            action(URI("http://127.0.0.1:${server.address.port}/emails"))
        } finally {
            server.stop(0)
        }
    }
}
