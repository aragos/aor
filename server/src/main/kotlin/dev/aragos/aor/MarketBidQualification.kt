package dev.aragos.aor

import dev.aragos.aor.ai.CARD_SURPLUS_VERSION
import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.hardAutomataVersion

/** Effective game setups qualified for the December 7 Hard controller's token-bid response. */
internal object MarketBidQualification {
    private val setups = QualifiedSetups("market-bids-2026-12-07.json")

    /** The controller recorded at creation, for local and registered rooms alike. */
    fun controllerVersion(playerCount: Int, rules: RuleOptions): String =
        if (CardSurplusQualification.includes(playerCount, rules)) CARD_SURPLUS_VERSION
        else if (setups.includes(playerCount, rules)) MARKET_BID_VERSION
        else hardAutomataVersion(playerCount)

    /** History edits can change the effective rules after game creation. */
    fun includes(state: GameState): Boolean = setups.includes(state)
}
