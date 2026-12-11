package dev.aragos.aor

import dev.aragos.aor.ai.BotObservation

/** Trial 62 qualified one setup with the ordinary European deck and draw. */
internal object CardSurplusQualification {
    private val rules = RuleOptions(map = MapRule.EUROPEAN)

    fun includes(playerCount: Int, options: RuleOptions): Boolean =
        playerCount == 6 && options == rules

    /** Override only an incumbent pass when the offered purchase leaves $30 after stabilization. */
    fun responses(
        state: GameState,
        view: GameView,
        observation: BotObservation,
    ): Map<String, String>? {
        if (
            state.rebuiltMarkerBonus != RebuiltMarkerBonus.EXCLUDE ||
                !includes(state.header.players.size, state.rules) ||
                observation.decision != "buy-card"
        )
            return null
        val price = view.cardPurchaseOffer?.cost ?: return null
        val stabilization = view.stabilizationCost ?: return null
        if (
            observation.availableCash - price < stabilization + 30 ||
                observation.candidates.none { it.command == "buy-card" }
        )
            return null
        return mapOf("pass" to "buy-card")
    }
}
