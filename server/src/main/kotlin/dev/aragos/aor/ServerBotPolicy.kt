package dev.aragos.aor

import dev.aragos.aor.ai.BotConfiguration
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.JointPolicyScope
import dev.aragos.aor.ai.LocalTokenNeighborMixture
import dev.aragos.aor.ai.TokenNeighborQuote

/** An explicit stored controller identity, separate from the legacy browser policy version. */
enum class ServerBotProfile(val version: String) {
    COORDINATED_83_SUPPORT_1("aor-coordinated-83-support-1"),
    COORDINATED_WIN_SUPPORT_1("aor-coordinated-win-support-1"),
    COORDINATED_ROBUST_SUPPORT_1("aor-coordinated-robust-support-1"),
    BROAD_HARD_1("aor-broad-hard-1"),
    THREE_PLAYER_HARD_1("aor-three-player-hard-1"),
    THREE_PLAYER_HARD_2("aor-three-player-hard-2"),
    CONTINUATION_HARD_1("aor-continuation-hard-1"),
    SIX_PLAYER_HARD_1("aor-six-player-hard-1"),
    PLAYTEST_RESPONSE_HARD_3("aor-playtest-response-hard-3"),
    PLAYTEST_RESPONSE_HARD_4("aor-playtest-response-hard-4"),
    PLAYTEST_RESPONSE_HARD_5("aor-playtest-response-hard-5"),
    PLAYTEST_RESPONSE_HARD_6("aor-playtest-response-hard-6"),
    INDULGENCE_RESPONSE_HARD_3("aor-indulgence-response-hard-3"),
    INDULGENCE_RESPONSE_HARD_4("aor-indulgence-response-hard-4"),
    INDULGENCE_RESPONSE_HARD_5("aor-indulgence-response-hard-5"),
    INDULGENCE_RESPONSE_HARD_6("aor-indulgence-response-hard-6"),
    RELIGION_RESPONSE_HARD_3("aor-religion-response-hard-3"),
    RELIGION_RESPONSE_HARD_4("aor-religion-response-hard-4"),
    RELIGION_RESPONSE_HARD_5("aor-religion-response-hard-5"),
    RELIGION_RESPONSE_HARD_6("aor-religion-response-hard-6"),
    INITIATIVE_RESPONSE_HARD_4("aor-initiative-response-hard-4"),
    INITIATIVE_RESPONSE_HARD_5("aor-initiative-response-hard-5"),
    INITIATIVE_RESPONSE_HARD_6("aor-initiative-response-hard-6"),
    MARKET_CONTROL_RESPONSE_HARD_3("aor-market-control-response-hard-3"),
    MARKET_CONTROL_RESPONSE_HARD_3_V2("aor-market-control-response-hard-3-v2"),
    MARKET_CONTROL_RESPONSE_HARD_3_V3("aor-market-control-response-hard-3-v3"),
    MARKET_CONTROL_RESPONSE_HARD_4("aor-market-control-response-hard-4"),
    MARKET_CONTROL_RESPONSE_HARD_4_V2("aor-market-control-response-hard-4-v2"),
    MARKET_CONTROL_RESPONSE_HARD_4_V3("aor-market-control-response-hard-4-v3"),
    MARKET_CONTROL_RESPONSE_HARD_5("aor-market-control-response-hard-5"),
    MARKET_CONTROL_RESPONSE_HARD_5_V2("aor-market-control-response-hard-5-v2"),
    MARKET_CONTROL_RESPONSE_HARD_5_V3("aor-market-control-response-hard-5-v3"),
    MARKET_CONTROL_RESPONSE_HARD_5_V4("aor-market-control-response-hard-5-v4"),
    MARKET_CONTROL_RESPONSE_HARD_5_V5("aor-market-control-response-hard-5-v5"),
    MARKET_CONTROL_RESPONSE_HARD_5_V6("aor-market-control-response-hard-5-v6"),
    MARKET_CONTROL_EXACT_FOUR_HARD_1("aor-market-control-exact-four-hard-1"),
    MARKET_CONTROL_RESPONSE_HARD_6("aor-market-control-response-hard-6"),
    MARKET_CONTROL_RESPONSE_HARD_6_V2("aor-market-control-response-hard-6-v2");

    fun supports(playerCount: Int, rules: RuleOptions): Boolean =
        BotConfiguration(
                playerCount = playerCount,
                map = rules.map,
                initialCard = rules.initialCard,
                deckModification = rules.deckModification,
                immediateMasterArtDiscard = rules.immediateMasterArtDiscard,
                drawThreeKeepTwo = rules.drawThreeKeepTwo,
            )
            .let(::supportsConfiguration)

    fun supports(observation: BotObservation, difficulty: BotDifficulty): Boolean =
        difficulty == BotDifficulty.HARD &&
            observation.rulesVersion == JointPolicyScope.RULES_VERSION &&
            observation.dataVersion == JointPolicyScope.DATA_VERSION &&
            observation.configuration?.let(::supportsConfiguration) == true

    private fun supportsConfiguration(configuration: BotConfiguration): Boolean =
        when (this) {
            BROAD_HARD_1 -> configuration != JointPolicyScope.configuration
            THREE_PLAYER_HARD_1,
            THREE_PLAYER_HARD_2 -> configuration.playerCount == 3
            CONTINUATION_HARD_1 ->
                configuration.playerCount in 4..5 && configuration != JointPolicyScope.configuration
            SIX_PLAYER_HARD_1 -> configuration.playerCount == 6
            PLAYTEST_RESPONSE_HARD_3,
            INDULGENCE_RESPONSE_HARD_3,
            RELIGION_RESPONSE_HARD_3,
            MARKET_CONTROL_RESPONSE_HARD_3,
            MARKET_CONTROL_RESPONSE_HARD_3_V2 -> configuration.playerCount == 3
            MARKET_CONTROL_RESPONSE_HARD_3_V3 ->
                configuration.playerCount == 3 && configuration.drawThreeKeepTwo
            PLAYTEST_RESPONSE_HARD_4,
            INDULGENCE_RESPONSE_HARD_4,
            RELIGION_RESPONSE_HARD_4,
            INITIATIVE_RESPONSE_HARD_4,
            MARKET_CONTROL_RESPONSE_HARD_4,
            MARKET_CONTROL_RESPONSE_HARD_4_V2,
            MARKET_CONTROL_RESPONSE_HARD_4_V3 ->
                configuration.playerCount == 4 && configuration != JointPolicyScope.configuration
            PLAYTEST_RESPONSE_HARD_5,
            INDULGENCE_RESPONSE_HARD_5,
            RELIGION_RESPONSE_HARD_5,
            INITIATIVE_RESPONSE_HARD_5,
            MARKET_CONTROL_RESPONSE_HARD_5,
            MARKET_CONTROL_RESPONSE_HARD_5_V2 -> configuration.playerCount == 5
            MARKET_CONTROL_RESPONSE_HARD_5_V3,
            MARKET_CONTROL_RESPONSE_HARD_5_V5 ->
                configuration.playerCount == 5 && configuration.drawThreeKeepTwo
            MARKET_CONTROL_RESPONSE_HARD_5_V4,
            MARKET_CONTROL_RESPONSE_HARD_5_V6 ->
                configuration.playerCount == 5 && !configuration.drawThreeKeepTwo
            PLAYTEST_RESPONSE_HARD_6,
            INDULGENCE_RESPONSE_HARD_6,
            RELIGION_RESPONSE_HARD_6,
            INITIATIVE_RESPONSE_HARD_6,
            MARKET_CONTROL_RESPONSE_HARD_6,
            MARKET_CONTROL_RESPONSE_HARD_6_V2 -> configuration.playerCount == 6
            else -> configuration == JointPolicyScope.configuration
        }

    companion object {
        fun fromVersion(version: String): ServerBotProfile? = entries.singleOrNull {
            it.version == version
        }
    }
}

/**
 * Immutable cached inference. Inputs contain only the acting seat's view and existing policy seed.
 */
interface ServerBotPolicy {
    val profile: ServerBotProfile
    val assetSha256: String
    val tokenNeighborMixture: LocalTokenNeighborMixture?
        get() = null

    /** If present, the game authority may quote the actor's same-phase finish. */
    val finalAdvanceGuard: FinalAdvanceGuard?
        get() = null

    fun choose(view: GameView, observation: BotObservation, seed: Int): String

    /**
     * Authority-owned quoting is optional; existing profiles keep their original inference path.
     */
    fun choose(
        view: GameView,
        observation: BotObservation,
        seed: Int,
        tokenQuote: TokenNeighborQuote,
    ): String = choose(view, observation, seed)
}

/** Creator-only proposal; submission still uses the ordinary fenced authoritative command path. */
data class BotPolicyProposal(
    val profile: String,
    val assetSha256: String,
    val command: String,
) {
    init {
        require(ServerBotProfile.fromVersion(profile) != null) {
            "A server proposal requires an explicit supported profile."
        }
        require(assetSha256.matches(Regex("[0-9a-f]{64}"))) {
            "A server proposal requires its exact immutable asset hash."
        }
        require(
            command.isNotBlank() && command.length <= 200 && '\n' !in command && '\r' !in command
        ) {
            "A server proposal requires one bounded canonical command."
        }
    }
}
