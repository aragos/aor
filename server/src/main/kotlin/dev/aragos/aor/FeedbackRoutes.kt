package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import io.ktor.http.ContentDisposition
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.application.call
import io.ktor.server.response.header
import io.ktor.server.response.respondBytes
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import java.util.Base64
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Allows a 2 MiB base64-encoded image plus the message and JSON envelope. */
internal const val MAX_FEEDBACK_BODY = 3 * 1024 * 1024

internal fun Route.feedbackRoutes(
    games: GameService,
    hosted: HostedServices?,
    store: FeedbackStore,
) {
    post("/api/games/{id}/feedback") {
        call.api {
            val access = call.gameAccess(hosted)
            val (game, player) =
                withContext(Dispatchers.IO) {
                    val game =
                        games.store.read(checkNotNull(call.parameters["id"]) { "Missing game ID." })
                    val player = games.authenticate(game, access)
                    if (player in game.bots) throw ServiceFailure(403, "GAME_MEMBERSHIP_REQUIRED")
                    game to player
                }
            val body = call.body(MAX_FEEDBACK_BODY)
            body.fieldsOnly("operationId", "revision", "message", "imagePng")
            val id = feedbackId(body.field("operationId").string())
            withContext(Dispatchers.IO) {
                val report = game.report(id, player, hosted?.accounts, body)
                store.submit(report)
            }
            call.respondJson(mapOf("id" to id), HttpStatusCode.Created)
        }
    }
    if (hosted == null) return
    get("/api/admin/feedback/count") {
        call.adminFeedback(hosted) {
            call.respondJson(mapOf("waitingCount" to store.waitingCount()))
        }
    }
    get("/api/admin/feedback") {
        call.adminFeedback(hosted) {
            val query = call.request.queryParameters
            val limit =
                query["limit"]?.let {
                    it.toIntOrNull()?.takeIf { value -> value in 1..100 }
                        ?: throw ServiceFailure(400, "INVALID_REQUEST")
                } ?: 50
            val waitingOnly =
                when (query["status"]) {
                    null,
                    "all" -> false
                    "waiting" -> true
                    else -> throw ServiceFailure(400, "INVALID_REQUEST")
                }
            val page = store.list(query["after"]?.let(::feedbackId), limit + 1, waitingOnly)
            call.respondJson(
                mapOf(
                    "reports" to page.take(limit),
                    "nextCursor" to page.getOrNull(limit - 1)?.id?.takeIf { page.size > limit },
                    "waitingCount" to store.waitingCount(),
                )
            )
        }
    }
    get("/api/admin/feedback/{feedbackId}") {
        call.adminFeedback(hosted) {
            val report = store.read(call.reportId())
            call.respondJson(
                mapOf(
                    "summary" to report.summary,
                    "gameLog" to report.gameLog,
                    "imagePng" to report.image?.let(Base64.getEncoder()::encodeToString),
                )
            )
        }
    }
    get("/api/admin/feedback/{feedbackId}/download") {
        call.adminFeedback(hosted) {
            val report = store.read(call.reportId())
            val name = "feedback-${report.summary.id}.zip"
            call.response.header(HttpHeaders.CacheControl, "no-store")
            call.response.header(
                HttpHeaders.ContentDisposition,
                ContentDisposition.Attachment.withParameter(
                        ContentDisposition.Parameters.FileName,
                        name,
                    )
                    .toString(),
            )
            call.respondBytes(feedbackArchive(report), ContentType.Application.Zip)
        }
    }
    post("/api/admin/feedback/{feedbackId}/review") {
        call.adminFeedback(hosted) {
            store.markReviewed(call.reportId())
            call.respondJson(mapOf("reviewed" to true))
        }
    }
}

private suspend fun ApplicationCall.adminFeedback(
    hosted: HostedServices,
    action: suspend () -> Unit,
) {
    api {
        withContext(Dispatchers.IO) {
            hosted.requireAdmin(hosted.identity(token()))
            action()
        }
    }
}

private fun feedbackId(text: String): UUID {
    val id = UUID.fromString(text)
    if (!id.toString().equals(text, ignoreCase = true)) throw ServiceFailure(400, "INVALID_REQUEST")
    return id
}

private fun ApplicationCall.reportId(): UUID =
    feedbackId(checkNotNull(parameters["feedbackId"]) { "The route requires a feedback ID." })

private fun StoredGame.report(
    id: UUID,
    player: PlayerId,
    accounts: AccountStore?,
    body: JsonNode,
): FeedbackReport {
    val message = body.field("message").string().trim()
    if (message.length !in 1..4000 || message.any { it.isISOControl() && it !in "\n\r\t" }) {
        throw ServiceFailure(400, "INVALID_FEEDBACK_MESSAGE")
    }
    val revision = body.field("revision").integer()
    val prefix = atRevision(revision)
    val image = body["imagePng"]?.takeUnless(JsonNode::isNull)?.string()?.let(::feedbackImage)
    val projection = HistoryProjection.forPlayer(prefix, player)
    val state = projection.state
    val seat = state.playerState(player)
    val summary =
        FeedbackSummary(
            id = id,
            gameId = this.id,
            gameName = name.value,
            playerId = player.value,
            playerName =
                accounts?.playerName(memberships[player], seat.player.name) ?: seat.player.name,
            stage = state.stage.name,
            capital = seat.capital,
            turnNumber = state.turnNumber,
            revision = revision,
            createdAt = System.currentTimeMillis(),
            message = message,
            hasImage = image != null,
        )
    val log =
        json.valueToTree<JsonNode>(
            mapOf("history" to projection.lines, "events" to projection.events)
        )
    return FeedbackReport(summary, log, image)
}
