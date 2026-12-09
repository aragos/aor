package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import io.ktor.server.application.call
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal fun Route.agreementRoutes(service: GameService, hosted: HostedServices?) {
    post("/api/games/{id}/agreements") {
        call.api {
            val id =
                checkNotNull(call.parameters["id"]) { "An agreement route requires a game ID." }
            val access = call.gameAccess(hosted)
            val request = call.body().agreementRequest(bot = false)
            call.respondJson(
                withContext(Dispatchers.IO) { service.writeAgreement(id, access, request) }
            )
        }
    }
    post("/api/games/{id}/bots/agreements") {
        call.api {
            val id =
                checkNotNull(call.parameters["id"]) { "An agreement route requires a game ID." }
            val access = call.gameAccess(hosted)
            val body = call.body()
            val request = body.agreementRequest(bot = true)
            call.respondJson(
                withContext(Dispatchers.IO) {
                    AgreementService.botWrite(
                        service,
                        id,
                        access,
                        seat = PlayerId(body.field("seat").string()),
                        runnerId = body.agreementUuid("runnerId").toString(),
                        epoch = body.field("epoch").integer(),
                        request = request,
                    )
                }
            )
        }
    }
}

private fun JsonNode.agreementRequest(bot: Boolean): AgreementRequest {
    val operation = AgreementOperation.valueOf(field("operation").string())
    val common = listOf("operation", "operationId", "expectedRevision", "expectedAgreementVersion")
    val authority = if (bot) listOf("seat", "runnerId", "epoch") else emptyList()
    val parameters =
        when (operation) {
            AgreementOperation.PROPOSE_PAYOUT -> listOf("target", "size")
            AgreementOperation.PROPOSE_ATTACK -> listOf("target", "allies")
            AgreementOperation.COUNTER -> listOf("offerId", "size")
            AgreementOperation.ACCEPT,
            AgreementOperation.JOIN,
            AgreementOperation.DECLINE,
            AgreementOperation.WITHDRAW -> listOf("offerId")
            AgreementOperation.PREFERENCE -> listOf("alwaysDecline")
        }
    fieldsOnly(*(common + authority + parameters).toTypedArray())
    return AgreementRequest(
        operationId = agreementUuid("operationId"),
        expectedRevision = field("expectedRevision").integer(),
        expectedAgreementVersion =
            if (bot) field("expectedAgreementVersion").integer()
            else this["expectedAgreementVersion"]?.integer(),
        operation = operation,
        target = this["target"]?.let { PlayerId(it.string()) },
        size = this["size"]?.let { PayoutSize.valueOf(it.string()) },
        allies = this["allies"]?.integer(),
        offerId = this["offerId"]?.let { agreementUuid("offerId") },
        alwaysDecline = this["alwaysDecline"]?.boolean(),
    )
}

private fun JsonNode.agreementUuid(key: String): UUID =
    GameDocuments.canonicalUuid(field(key).string())
