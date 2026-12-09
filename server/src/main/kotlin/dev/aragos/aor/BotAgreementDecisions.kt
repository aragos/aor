package dev.aragos.aor

import dev.aragos.aor.ai.AgreementPolicy
import dev.aragos.aor.ai.AgreementPosition
import java.util.UUID

/** JVM entry points for playing a simulated seat from the identical projection as its browser. */
object BotAgreementDecisions {
    @JvmStatic
    fun negotiate(work: BotAgreementSeat, operationId: UUID, revision: Int): AgreementRequest? =
        AgreementPolicy.negotiate(work.position())?.let { choice ->
            AgreementRequest(
                operationId = operationId,
                expectedRevision = revision,
                operation = choice.operation,
                target = choice.target,
                size = choice.size,
                allies = choice.allies,
                offerId = choice.offerId,
            )
        }

    @JvmStatic
    fun promisedPlay(work: BotAgreementSeat): String? =
        AgreementPolicy.promisedPlay(work.position())

    private fun BotAgreementSeat.position() =
        AgreementPosition(
            seat = seat,
            table = table,
            scores = scores,
            cards = cards,
            played = played,
            playing = playing,
        )
}
