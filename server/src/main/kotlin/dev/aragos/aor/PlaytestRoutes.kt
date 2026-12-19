package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import io.ktor.server.application.call
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal fun JsonNode.playtestResponse(): PlaytestResponse {
    fieldsOnly("revision", "skip", "difficulty", "comment")
    return PlaytestResponse(
        revision = field("revision").integer(),
        skip = field("skip").boolean(),
        difficulty = this["difficulty"]?.takeUnless(JsonNode::isNull)?.integer(),
        comment = this["comment"]?.takeUnless(JsonNode::isNull)?.string(),
    )
}

internal fun Route.playtestRoutes(service: GameService, hosted: HostedServices?) {
    post("/api/playtests/eligibility") {
        call.api {
            val body = call.body()
            body.fieldsOnly("players", "options")
            val eligible =
                PurchaseQualification.includes(body.field("players").integer(), body.rules())
            call.respondJson(mapOf("eligible" to eligible))
        }
    }
    post("/api/games/{id}/playtest") {
        call.api {
            val response = call.body().playtestResponse()
            val access = call.gameAccess(hosted)
            call.respondJson(
                withContext(Dispatchers.IO) {
                    service.answerPlaytest(call.gameId(), access, response)
                }
            )
        }
    }
    post("/api/games/{id}/playtest/withdraw") {
        call.api {
            call.body().fieldsOnly()
            val access = call.gameAccess(hosted)
            withContext(Dispatchers.IO) {
                service.withdrawPlaytest(call.gameId(), access)
            }
            call.respondJson(mapOf("withdrawn" to true))
        }
    }
    post("/api/games/{id}/playtest/rematch") {
        call.api {
            call.body().fieldsOnly()
            call.respondJson(
                withContext(Dispatchers.IO) {
                    val access =
                        if (hosted == null) GameAccess.SeatToken(call.token())
                        else {
                            val creator = hosted.account(hosted.identity(call.token()))
                            if (!hosted.mayCreate(creator)) {
                                throw ServiceFailure(403, "GAME_CREATION_FORBIDDEN")
                            }
                            GameAccess.Account(creator.id)
                        }
                    service.rematch(call.gameId(), access)
                }
            )
        }
    }
}
