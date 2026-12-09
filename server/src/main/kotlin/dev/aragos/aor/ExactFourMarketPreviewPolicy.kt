package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotModel
import dev.aragos.aor.ai.BotModels
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.BotPolicy
import dev.aragos.aor.ai.JointPolicySelector
import dev.aragos.aor.ai.JointSupportProfile
import java.nio.file.Files
import java.nio.file.Path
import java.security.MessageDigest
import java.util.HexFormat

/** Legacy four-player browser policy with the qualified early and middle epoch marker weight. */
internal class ExactFourMarketPreviewPolicy
private constructor(
    private val ordinary: BotModel,
    private val joint: JointPolicySelector,
) : ServerBotPolicy {
    override val profile = ServerBotProfile.MARKET_CONTROL_EXACT_FOUR_HARD_1
    override val assetSha256 = JOINT_SHA256
    private val markerIncome =
        ordinary.copy(
            weights = ordinary.weights + (BotEconomicFeature.MARKET_MARKER_INCOME.key to 2.0)
        )

    override fun choose(view: GameView, observation: BotObservation, seed: Int): String {
        if (joint.controls(observation.decision)) return joint.choose(view, observation, seed)
        val expansionEpoch = observation.decision == "expand" && view.currentEpoch in 1..2
        return BotPolicy.choose(
            observation,
            BotDifficulty.HARD,
            seed,
            if (expansionEpoch) markerIncome else ordinary,
        )
    }

    companion object {
        private const val JOINT_SHA256 =
            "9c9e508bfc220ea364fd328a9b867e0664fd05495ee64f245638a08786799451"
        private const val MAX_ASSET_BYTES = 48_000_000

        fun read(path: Path): ExactFourMarketPreviewPolicy {
            val bytes = Files.newInputStream(path).use { it.readNBytes(MAX_ASSET_BYTES + 1) }
            require(bytes.size in 1..MAX_ASSET_BYTES) {
                "The joint market-control asset must fit its 48 MB bound."
            }
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            require(HexFormat.of().formatHex(digest) == JOINT_SHA256) {
                "The market-control preview requires the exact evaluated four-player joint asset."
            }
            val model = ObjectMapper().readTree(bytes)
            val support = JointSupportProfile.KNOWN_OWN_CHAOS_1
            require(model.required("supportProfile").textValue() == support.version) {
                "The evaluated joint asset requires its original support profile."
            }
            return ExactFourMarketPreviewPolicy(
                ordinary = baseline(model.required("ordinaryBaseline")),
                joint =
                    JointPolicySelector(
                        ordinary = baseline(model.required("cardBaseline")),
                        purchaseBaseline = baseline(model.required("purchaseBaseline")),
                        card = readPolicyParameters(model.required("cardModel")).card(),
                        purchase = readPolicyParameters(model.required("purchaseModel")).purchase(),
                        support = support,
                    ),
            )
        }

        private fun baseline(value: JsonNode): BotModel =
            BotModels.fromSerializedWeights(
                value.required("weights").properties().associate { (name, weight) ->
                    name to weight.doubleValue()
                },
                value.required("schemaVersion").intValue(),
            )
    }
}
