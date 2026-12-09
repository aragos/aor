package dev.aragos.aor

import io.ktor.server.application.Application
import io.ktor.server.application.ApplicationStopping
import io.ktor.server.application.log
import java.io.IOException
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.time.Duration
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.runInterruptible

/**
 * Credentials are server-only. The configured origin supplies the link independently of requests.
 */
internal class FeedbackMailSettings
private constructor(
    val apiKey: String,
    val sender: String,
    val recipient: String,
    val inbox: URI,
) {
    companion object {
        fun fromEnvironment(environment: Map<String, String>): FeedbackMailSettings? {
            val apiKey = environment["AOR_FEEDBACK_RESEND_API_KEY"]?.trim()
            val sender = environment["AOR_FEEDBACK_EMAIL_FROM"]?.trim()
            val recipient = environment["AOR_FEEDBACK_EMAIL_TO"]?.trim()
            if (listOf(apiKey, sender, recipient).all { it.isNullOrEmpty() }) return null
            require(!apiKey.isNullOrEmpty() && apiKey.all { it.code in 33..126 }) {
                "Feedback email requires AOR_FEEDBACK_RESEND_API_KEY."
            }
            require(!sender.isNullOrEmpty()) { "Feedback email requires AOR_FEEDBACK_EMAIL_FROM." }
            require(!recipient.isNullOrEmpty()) { "Feedback email requires AOR_FEEDBACK_EMAIL_TO." }
            val originText = environment["AOR_PUBLIC_ORIGIN"] ?: environment["RENDER_EXTERNAL_URL"]
            val origin = originText?.let { runCatching { URI(it) }.getOrNull() }
            require(
                origin != null &&
                    origin.scheme == "https" &&
                    origin.host != null &&
                    origin.rawUserInfo == null &&
                    origin.path in setOf("", "/") &&
                    origin.rawQuery == null &&
                    origin.rawFragment == null
            ) {
                "Feedback email requires an HTTPS origin in AOR_PUBLIC_ORIGIN or RENDER_EXTERNAL_URL."
            }
            return FeedbackMailSettings(
                apiKey,
                sender,
                recipient,
                origin.resolve("/play?feedback=1"),
            )
        }
    }
}

/** The queue identifier is stable across claims and becomes the provider's idempotency key. */
internal class FeedbackMailer(
    private val settings: FeedbackMailSettings,
    private val endpoint: URI = URI("https://api.resend.com/emails"),
) {
    private val client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build()

    fun send(notificationId: UUID) {
        val body =
            mapOf(
                "from" to settings.sender,
                "to" to listOf(settings.recipient),
                "subject" to "Age of Renaissance player feedback is waiting",
                "text" to
                    "Player feedback is ready for review. Sign in to the administrator inbox:\n\n" +
                        settings.inbox,
            )
        val request =
            HttpRequest.newBuilder(endpoint)
                .timeout(Duration.ofSeconds(15))
                .header("Authorization", "Bearer ${settings.apiKey}")
                .header("Content-Type", "application/json")
                .header("Idempotency-Key", "feedback/$notificationId")
                .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body)))
                .build()
        val status = client.send(request, HttpResponse.BodyHandlers.discarding()).statusCode()
        if (status !in 200..299) {
            throw IOException("Feedback email provider returned HTTP $status.")
        }
    }
}

internal fun deliverFeedbackNotification(
    store: FeedbackStore,
    send: (UUID) -> Unit,
    now: () -> Long = System::currentTimeMillis,
) {
    val notification = store.claimNotification(now(), leaseMillis = 60_000) ?: return
    try {
        send(notification.id)
    } catch (failure: IOException) {
        store.retryNotification(notification, retryAt = now() + 60_000)
        throw failure
    }
    store.completeNotification(notification)
}

internal fun Application.launchFeedbackNotifications(store: FeedbackStore) {
    val settings =
        try {
            FeedbackMailSettings.fromEnvironment(System.getenv()) ?: return
        } catch (failure: IllegalArgumentException) {
            log.warn("Feedback email is disabled. {}", failure.message)
            return
        }
    val mailer = FeedbackMailer(settings)
    val worker =
        launch(Dispatchers.IO) {
            while (isActive) {
                try {
                    runInterruptible { deliverFeedbackNotification(store, mailer::send) }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (failure: Exception) {
                    log.warn("Feedback notification delivery will retry.", failure)
                }
                delay(15_000)
            }
        }
    monitor.subscribe(ApplicationStopping) { worker.cancel() }
}
