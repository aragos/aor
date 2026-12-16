@file:OptIn(ExperimentalJsExport::class)

package dev.aragos.aor.ai

import dev.aragos.aor.AgreementAttackTarget
import dev.aragos.aor.AgreementCardProspect
import dev.aragos.aor.AgreementKind
import dev.aragos.aor.AgreementOperation
import dev.aragos.aor.AgreementResponse
import dev.aragos.aor.BotPlayedCard
import dev.aragos.aor.PayoutRange
import dev.aragos.aor.PayoutScale
import dev.aragos.aor.PayoutSize
import dev.aragos.aor.PlayerId
import dev.aragos.aor.TableAgreementOffer
import dev.aragos.aor.TableAgreementsView
import kotlin.js.ExperimentalJsExport
import kotlin.js.JSON
import kotlin.js.JsExport

/**
 * Return public terms as JSON; IDs, authentication and concurrency versions are set by the host.
 */
@JsExport
fun negotiateAgreement(workJson: String): String? {
    val choice = AgreementPolicy.negotiate(readAgreementPosition(workJson)) ?: return null
    val raw = js("({})")
    raw.operation = choice.operation.name
    choice.target?.let { raw.target = it.value }
    choice.offerId?.let { raw.offerId = it }
    choice.size?.let { raw.size = it.name }
    choice.allies?.let { raw.allies = it }
    return JSON.stringify(raw)
}

/** The canonical card command for a signed plan, or null to use ordinary card policy. */
@JsExport
fun promisedAgreementPlay(workJson: String): String? =
    AgreementPolicy.promisedPlay(readAgreementPosition(workJson))

private fun readAgreementPosition(json: String): AgreementPosition<String> {
    val raw = JSON.parse<dynamic>(json)
    val table = raw.table
    return AgreementPosition(
        seat = PlayerId(raw.seat as String),
        table =
            TableAgreementsView(
                windowId = table.windowId as String?,
                turn = (table.turn as Number?)?.toInt(),
                remainingPlayers = playerIds(table.remainingPlayers),
                scale = payoutScale(table.scale),
                alwaysDecline = table.alwaysDecline as Boolean?,
                payoutTargets = playerIds(table.payoutTargets),
                attackTargets =
                    (table.attackTargets as Array<dynamic>).map {
                        AgreementAttackTarget(
                            PlayerId(it.target as String),
                            (it.maxAllies as Number).toInt(),
                        )
                    },
                offers = (table.offers as Array<dynamic>).map(::readAgreementOffer),
            ),
        scores = playerAmounts(raw.scores),
        cards =
            (raw.cards as Array<dynamic>).map {
                AgreementCardProspect(
                    it.command as String,
                    playerAmounts(it.payouts),
                    (it.target as String?)?.let(::PlayerId),
                )
            },
        played =
            (raw.played as Array<dynamic>).map {
                BotPlayedCard(
                    (it.revision as Number).toInt(),
                    playerAmounts(it.payouts),
                    (it.target as String?)?.let(::PlayerId),
                )
            },
        playing = raw.playing as Boolean,
    )
}

private fun readAgreementOffer(raw: dynamic): TableAgreementOffer<String> =
    TableAgreementOffer(
        id = raw.id as String,
        revision = (raw.revision as Number).toInt(),
        turn = (raw.turn as Number).toInt(),
        windowId = raw.windowId as String,
        proposer = PlayerId(raw.proposer as String),
        kind = AgreementKind.valueOf(raw.kind as String),
        target = PlayerId(raw.target as String),
        size = (raw.size as String?)?.let(PayoutSize::valueOf),
        returnSize = (raw.returnSize as String?)?.let(PayoutSize::valueOf),
        scale = payoutScale(raw.scale),
        allies = (raw.allies as Number).toInt(),
        responses =
            (raw.responses as Array<dynamic>).map {
                AgreementResponse(
                    PlayerId(it.player as String),
                    AgreementOperation.valueOf(it.operation as String),
                    (it.revision as Number).toInt(),
                    (it.size as String?)?.let(PayoutSize::valueOf),
                )
            },
        signatories = playerIds(raw.signatories),
        pendingResponders = playerIds(raw.pendingResponders),
        agreed = raw.agreed as Boolean,
        operations = (raw.operations as Array<String>).map(AgreementOperation::valueOf),
    )

private fun playerIds(raw: dynamic): List<PlayerId> = (raw as Array<String>).map(::PlayerId)

private fun playerAmounts(raw: dynamic): Map<PlayerId, Int> =
    (js("Object.keys(raw)") as Array<String>).associate {
        PlayerId(it) to (raw[it] as Number).toInt()
    }

private fun payoutScale(raw: dynamic): PayoutScale? {
    if (raw == null) return null
    val ranges = raw.ranges
    return PayoutScale(
        mediumFrom = (raw.mediumFrom as Number).toInt(),
        highFrom = (raw.highFrom as Number).toInt(),
        ranges =
            if (ranges == null) null
            else {
                (js("Object.keys(ranges)") as Array<String>).associate { size ->
                    val range = ranges[size]
                    PayoutSize.valueOf(size) to
                        PayoutRange(
                            min = (range.min as Number).toInt(),
                            max = (range.max as Number).toInt(),
                        )
                }
            },
    )
}
