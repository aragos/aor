package dev.aragos.aor

import dev.aragos.aor.ai.STRATEGY_VERSION

/** Assignment uses the effective setup. The opt-in purchase study retains its two original arms. */
internal object StrategyQualification {
    private val setups = QualifiedSetups("strategy-2026-12-23.json", RebuiltMarkerBonus.INCLUDE)
    private val enabled = newAssignmentsEnabled("AOR_STRATEGY_POLICY")

    val latestVersion: String =
        if (enabled) STRATEGY_VERSION else PurchaseQualification.latestVersion

    fun controllerVersion(
        playerCount: Int,
        rules: RuleOptions,
        study: PlaytestVersion? = null,
    ): String {
        if (study == null && enabled && setups.includes(playerCount, rules)) {
            return STRATEGY_VERSION
        }
        return PurchaseQualification.controllerVersion(
            playerCount,
            rules,
            incumbent = study == PlaytestVersion.INCUMBENT,
        )
    }

    /**
     * A saved seat follows edits to the effective rules, independently of the assignment switch.
     */
    fun appliesTo(state: GameState): Boolean =
        state.rebuiltMarkerBonus == RebuiltMarkerBonus.INCLUDE && setups.includes(state)
}
