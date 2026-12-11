package dev.aragos.aor

import dev.aragos.aor.ai.CARD_SURPLUS_VERSION
import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.hardAutomataVersion

/** Effective game setups qualified for the December 7 Hard controller's token-bid response. */
internal object MarketBidQualification {
    private data class Setup(val playerCount: Int, val rules: RuleOptions)

    /** The packaged rows are the qualification report's `qualified-settings.json` artifact. */
    private val setups: Set<Setup> =
        checkNotNull(javaClass.getResourceAsStream("/automata/market-bids-2026-12-07.json")) {
                "The market-bid qualification table must be packaged with the server."
            }
            .use { input ->
                json.readTree(input).array().mapTo(mutableSetOf()) { row ->
                    require(row.field("rebuiltMarkerBonus").string() == "exclude") {
                        "Market-bid qualification only covers publicly playable game setups."
                    }
                    Setup(
                        playerCount = row.field("count").integer(),
                        rules =
                            RuleOptions(
                                deckModification = row.field("deckModification").boolean(),
                                initialCard =
                                    InitialCardRule.entries.single {
                                        it.commandValue == row.field("initialCard").string()
                                    },
                                immediateMasterArtDiscard =
                                    row.field("immediateMasterArtDiscard").boolean(),
                                map =
                                    MapRule.entries.single {
                                        it.commandValue == row.field("map").string()
                                    },
                                drawThreeKeepTwo = row.field("drawThree").boolean(),
                            ),
                    )
                }
            }

    /** The controller recorded at creation, for local and registered rooms alike. */
    fun controllerVersion(playerCount: Int, rules: RuleOptions): String =
        if (CardSurplusQualification.includes(playerCount, rules)) CARD_SURPLUS_VERSION
        else if (Setup(playerCount, rules) in setups) MARKET_BID_VERSION
        else hardAutomataVersion(playerCount)

    /** History edits can change the effective rules after game creation. */
    fun includes(state: GameState): Boolean =
        state.rebuiltMarkerBonus == RebuiltMarkerBonus.EXCLUDE &&
            Setup(state.header.players.size, state.rules) in setups
}
