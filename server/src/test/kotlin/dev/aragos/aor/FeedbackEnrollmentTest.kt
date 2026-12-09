package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import kotlin.test.Test
import org.junit.Rule
import org.junit.rules.TemporaryFolder

class FeedbackEnrollmentTest {
    @get:Rule val folder = TemporaryFolder()

    private val registered = "feedback-4-" + "a".repeat(64)

    @Test
    fun newOptInTablePersistsTheRegisteredVersionOnEveryAutomatedSeat() = testApplication {
        val directory = folder.root.toPath()
        application { module(createGameService(directory, FixedRandom())) }
        val result =
            client.post("/api/games") {
                contentType(ContentType.Application.Json)
                setBody(request(registered))
            }
        val reopened = createGameService(directory, FixedRandom())
        val gameId = json.readTree(result.bodyAsText()).required("gameId").asText()
        assertThat(reopened.store.read(gameId).bots.values.map(AutomatedPlayer::policyVersion))
            .containsExactly(registered, registered, registered)
    }

    @Test
    fun unregisteredChallengerIsRejectedAtCreation() = testApplication {
        application { module(createGameService(folder.root.toPath(), FixedRandom())) }
        val result =
            client.post("/api/games") {
                contentType(ContentType.Application.Json)
                setBody(request("feedback-4-" + "b".repeat(64)))
            }
        assertThat(result.status).isEqualTo(HttpStatusCode.BadRequest)
    }

    private fun request(version: String): String =
        json.writeValueAsString(
            mapOf(
                "players" to listOf("Alice"),
                "bots" to List(3) { mapOf("policyVersion" to version) },
            )
        )
}
