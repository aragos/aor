package dev.aragos.aor

import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.PURCHASE_VERSION

/** The frozen purchase-v1 selection, restricted to the two independently qualified table sizes. */
internal object PurchaseQualification {
    private val setups = QualifiedSetups("advance-purchases-2026-12-19.json")
    private val enabled =
        when (System.getenv("AOR_PURCHASE_POLICY")) {
            null,
            "true" -> true
            "false" -> false
            else -> error("AOR_PURCHASE_POLICY must be true or false.")
        }

    val latestVersion: String = if (enabled) PURCHASE_VERSION else MARKET_BID_VERSION

    /** New-game eligibility, including the operational switch for rolling back assignments. */
    fun includes(playerCount: Int, rules: RuleOptions): Boolean =
        enabled && setups.includes(playerCount, rules)

    /** All automated seats share one controller. The incumbent uses the pre-study setup route. */
    fun controllerVersion(
        playerCount: Int,
        rules: RuleOptions,
        incumbent: Boolean = false,
    ): String =
        if (!incumbent && includes(playerCount, rules)) PURCHASE_VERSION
        else MarketBidQualification.controllerVersion(playerCount, rules)

    /** Recheck edited rules for an existing purchase seat, independently of new-game routing. */
    fun appliesTo(state: GameState): Boolean = setups.includes(state)
}
