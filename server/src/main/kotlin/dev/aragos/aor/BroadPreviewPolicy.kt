package dev.aragos.aor

import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotModel
import dev.aragos.aor.ai.BotModels
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.BotPolicy
import dev.aragos.aor.ai.BotPurchaseFeature
import dev.aragos.aor.ai.PersistentLowBidResponse
import dev.aragos.aor.ai.PhaseInitiativeConfig
import dev.aragos.aor.ai.PhaseInitiativePolicy
import java.nio.file.Files
import java.nio.file.Path
import java.security.MessageDigest
import java.util.HexFormat

/** Locally admitted Hard model with the independently tested same-phase advance guard. */
internal class BroadPreviewPolicy
private constructor(
    private val model: BotModel,
    override val profile: ServerBotProfile,
    override val assetSha256: String,
    private val initiative: PhaseInitiativeConfig?,
    private val varyCapital: Boolean,
    private val drawThreeModel: BotModel?,
) : ServerBotPolicy {
    override val finalAdvanceGuard = FinalAdvanceGuard(currentLead = 100, projectedLead = 250)

    override fun choose(view: GameView, observation: BotObservation, seed: Int): String {
        val selectedModel = if (view.rules.drawThreeKeepTwo) drawThreeModel ?: model else model
        val ordinary = BotPolicy.choose(observation, BotDifficulty.HARD, seed, selectedModel)
        return when {
            observation.decision == "bid-capital" && varyCapital ->
                PhaseInitiativePolicy.varyCapitalBid(observation, ordinary, seed)
            observation.decision == "buy-tokens" && initiative != null ->
                PhaseInitiativePolicy.bid(
                    view,
                    PlayerId(observation.playerId),
                    ordinary,
                    seed,
                    initiative,
                )
            else -> ordinary
        }
    }

    companion object {
        private const val MODEL_SHA256 =
            "a479db4b3c7f580ce9979049fe407cbde4db22bf75b76d3cc54ac6f2039ce500"

        private const val THREE_PLAYER_SHA256 =
            "d2e20ce7abdbaeeb4620ac5fc5947471ad1364509ab4f9cbd60b7ea0fda74e3b"

        private const val THREE_PLAYER_CONTINUATION_SHA256 =
            "7446542a3e85f3db8b31d0fda632ae0d4f1ff809188b68cfda5899841ff57624"

        private const val CONTINUATION_SHA256 =
            "956b39695f744ce835a72af6452e33d061b74479a8b13938e3b968f18ce4556e"

        fun read(path: Path): BroadPreviewPolicy =
            read(path, ServerBotProfile.BROAD_HARD_1, MODEL_SHA256)

        fun readThreePlayer(path: Path): BroadPreviewPolicy =
            read(path, ServerBotProfile.THREE_PLAYER_HARD_1, THREE_PLAYER_SHA256)

        fun readThreePlayerContinuation(path: Path): BroadPreviewPolicy =
            read(path, ServerBotProfile.THREE_PLAYER_HARD_2, THREE_PLAYER_CONTINUATION_SHA256)

        fun readContinuation(path: Path): BroadPreviewPolicy =
            read(path, ServerBotProfile.CONTINUATION_HARD_1, CONTINUATION_SHA256)

        fun readSixPlayer(path: Path): BroadPreviewPolicy =
            read(
                path,
                ServerBotProfile.SIX_PLAYER_HARD_1,
                MODEL_SHA256,
                initiative = PhaseInitiativePolicy.conservative,
            )

        fun readPlaytestResponse(
            path: Path,
            count: Int,
            response: PreviewResponse = PreviewResponse.PLAYTEST,
        ): BroadPreviewPolicy {
            require(count in response.playerCounts) {
                "The ${response.profileSegment} response is unavailable for $count players."
            }
            val hash =
                when (count) {
                    3 -> THREE_PLAYER_CONTINUATION_SHA256
                    4,
                    5 -> CONTINUATION_SHA256
                    6 -> MODEL_SHA256
                    else -> error("The playtest response requires three to six players.")
                }
            val profile =
                requireNotNull(
                    ServerBotProfile.fromVersion(
                        "aor-${response.profileSegment}-response-hard-$count${response.profileSuffix}"
                    )
                ) {
                    "The playtest response requires a registered profile for $count players."
                }
            val enhancedIndulgence = response != PreviewResponse.PLAYTEST
            val weights = buildMap {
                if (count == 5) put(BotPurchaseFeature.OVERSEAS_ACCESS.key, .6)
                if (enhancedIndulgence || count == 5) {
                    put(
                        BotPurchaseFeature.INDULGENCE_SWING.key,
                        if (enhancedIndulgence) 6.0 else 2.0,
                    )
                    put(
                        BotPurchaseFeature.INDULGENCE_COUNTER.key,
                        if (enhancedIndulgence) 8.0 else 3.0,
                    )
                }
                if (
                    response == PreviewResponse.RELIGION ||
                        response == PreviewResponse.INITIATIVE ||
                        response.markerIncome != null
                ) {
                    put(BotPurchaseFeature.PATRONAGE_ACCESS.key, 20.0)
                    put(BotPurchaseFeature.RELIEF_TIER.key, 20.0)
                }
                response.markerIncome?.let { markerIncome ->
                    val held =
                        when (count) {
                            3 -> .14
                            4 -> .08
                            else -> .20
                        }
                    val public =
                        when (count) {
                            3 -> .35
                            4 -> .22617
                            else -> .27
                        }
                    put(BotEconomicFeature.HELD_COMMODITY.key, held)
                    put(BotEconomicFeature.PUBLIC_COMMODITY.key, public)
                    put(BotEconomicFeature.COMMODITY_DENIAL.key, if (count == 4) .12422 else .10)
                    put(BotEconomicFeature.MARKET_MARKER_INCOME.key, markerIncome)
                    if (count == 3 || count == 6) {
                        put("opponentCash", -.55)
                        put(BotEconomicFeature.REACHABLE_RETENTION.key, .30)
                    }
                }
            }
            return read(
                path,
                profile,
                hash,
                weights,
                initiative = response.initiative(count),
                varyCapital = count == 5,
                drawThreeMarkerIncome =
                    response.drawThreeMarkerIncome
                        ?: if (count == 3 && response.markerIncome != null) .8 else null,
            )
        }

        private fun read(
            path: Path,
            profile: ServerBotProfile,
            expectedHash: String,
            overrides: Map<String, Double> = emptyMap(),
            initiative: PhaseInitiativeConfig? = null,
            varyCapital: Boolean = false,
            drawThreeMarkerIncome: Double? = null,
        ): BroadPreviewPolicy {
            require(Files.size(path) in 1..1_000_000L) {
                "The Hard preview asset must fit the ordinary model size limit."
            }
            val bytes = Files.readAllBytes(path)
            val hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes))
            require(hash == expectedHash) {
                "The Hard preview asset must match the model validated with the advance guard."
            }
            val root = ObjectMapper().readTree(bytes)
            require(
                root["rulesVersion"]?.asText() == RULES_VERSION &&
                    root["dataVersion"]?.asText() == DATA_VERSION
            ) {
                "The Hard preview asset requires the current rules and catalog."
            }
            val weights =
                root["weights"].properties().associate { (name, value) ->
                    name to value.doubleValue()
                }
            val model =
                BotModels.fromSerializedWeights(
                    weights + overrides,
                    schemaVersion = root["schemaVersion"].intValue(),
                )
            return BroadPreviewPolicy(
                model = model,
                profile = profile,
                assetSha256 = hash,
                initiative = initiative,
                varyCapital = varyCapital,
                drawThreeModel =
                    drawThreeMarkerIncome?.let { income ->
                        val key = BotEconomicFeature.MARKET_MARKER_INCOME.key
                        model.copy(weights = model.weights + (key to income))
                    },
            )
        }
    }
}

/** Versioned local response settings in descending order of precedence for new Hard seats. */
internal enum class PreviewResponse(
    val profileSegment: String,
    val playerCounts: List<Int> = (3..6).toList(),
    val markerIncome: Double? = null,
    val profileSuffix: String = "",
    val earlierOrderBias: Double? = null,
    val secureMarkerIncome: Double = 0.0,
    val drawThreeMarkerIncome: Double? = null,
    val maximumTokenLoss: Int? = null,
) {
    MARKET_CONTROL_THREE_DRAW_THREE_V3(
        "market-control",
        listOf(3),
        markerIncome = 2.0,
        profileSuffix = "-v3",
        earlierOrderBias = .324,
        drawThreeMarkerIncome = 1.184,
    ),
    MARKET_CONTROL_THREE_V2(
        "market-control",
        listOf(3),
        markerIncome = 2.0,
        profileSuffix = "-v2",
        earlierOrderBias = .324,
    ),
    MARKET_CONTROL_FOUR_V3(
        "market-control",
        listOf(4),
        markerIncome = 3.0,
        profileSuffix = "-v3",
        earlierOrderBias = .12,
    ),
    MARKET_CONTROL_FOUR_V2("market-control", listOf(4), markerIncome = 3.0, profileSuffix = "-v2"),
    MARKET_CONTROL_FIVE_SINGLE_CARD_V6(
        "market-control",
        listOf(5),
        markerIncome = 3.5,
        profileSuffix = "-v6",
        earlierOrderBias = .12,
        maximumTokenLoss = 3,
    ),
    MARKET_CONTROL_FIVE_DRAW_THREE_V5(
        "market-control",
        listOf(5),
        markerIncome = 3.5,
        profileSuffix = "-v5",
        earlierOrderBias = .12,
        maximumTokenLoss = 3,
    ),
    MARKET_CONTROL_FIVE_SINGLE_CARD_V4(
        "market-control",
        listOf(5),
        markerIncome = 3.5,
        profileSuffix = "-v4",
        earlierOrderBias = .12,
    ),
    MARKET_CONTROL_FIVE_DRAW_THREE_V3(
        "market-control",
        listOf(5),
        markerIncome = 3.5,
        profileSuffix = "-v3",
        secureMarkerIncome = .25,
    ),
    MARKET_CONTROL_V2("market-control", listOf(5), markerIncome = 3.5, profileSuffix = "-v2"),
    MARKET_CONTROL_SIX_V2(
        "market-control",
        listOf(6),
        markerIncome = 2.0,
        profileSuffix = "-v2",
        earlierOrderBias = .24,
    ),
    MARKET_CONTROL("market-control", markerIncome = 2.0),
    INITIATIVE("initiative", playerCounts = listOf(4, 5, 6)),
    RELIGION("religion"),
    INDULGENCE("indulgence"),
    PLAYTEST("playtest");

    fun assetSetting(count: Int): String =
        "AOR_${profileSegment.uppercase().replace('-', '_')}_RESPONSE_${count}_ASSET"

    fun initiative(count: Int): PhaseInitiativeConfig =
        when {
            count == 3 || (this != INITIATIVE && markerIncome == null) ->
                PhaseInitiativePolicy.response(
                    maximumTokenLoss = 6,
                    earlyBias = earlierOrderBias ?: .30,
                )
            count == 5 ->
                PhaseInitiativePolicy.response(
                    maximumTokenLoss = maximumTokenLoss ?: 6,
                    earlyBias = .30,
                    lowBidResponse =
                        PersistentLowBidResponse(
                            tokenMargin = 1,
                            earlyBias = earlierOrderBias ?: .48,
                        ),
                    secureMarkerIncome = secureMarkerIncome,
                )
            else ->
                PhaseInitiativePolicy.response(
                    maximumTokenLoss = 8,
                    earlyBias = earlierOrderBias ?: .48,
                )
        }
}
