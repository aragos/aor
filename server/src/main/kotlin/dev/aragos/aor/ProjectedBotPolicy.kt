package dev.aragos.aor

import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.CARD_SURPLUS_VERSION
import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.MarketBidPolicy
import dev.aragos.aor.ai.PURCHASE_VERSION
import dev.aragos.aor.ai.QUALIFIED_OPENING_AND_PATRONAGE_VERSION
import dev.aragos.aor.ai.QualifiedHardPolicy
import dev.aragos.aor.ai.QualifiedPurchasePolicy
import dev.aragos.aor.ai.STRATEGY_VERSION
import dev.aragos.aor.ai.StrategyPolicy

/**
 * The recorded seat's policy at one decision, including the effective setup after history edits.
 */
internal class ProjectedBotPolicy(storedVersion: String, private val state: GameState) {
    private val count = state.header.players.size
    private val strategy =
        storedVersion == STRATEGY_VERSION && StrategyQualification.appliesTo(state)

    // The strategy was fitted over the pre-purchase controller. Outside its selection, return to
    // the incumbent including the December 19 purchases wherever those were qualified.
    private val baseVersion =
        when {
            storedVersion != STRATEGY_VERSION -> storedVersion
            !strategy && PurchaseQualification.appliesTo(state) -> PURCHASE_VERSION
            else -> MarketBidQualification.controllerVersion(count, state.rules)
        }
    private val marketBids = baseVersion == PURCHASE_VERSION || baseVersion == MARKET_BID_VERSION
    private val qualified = baseVersion == QUALIFIED_OPENING_AND_PATRONAGE_VERSION || marketBids

    fun observation(baseline: BotObservation, view: GameView): BotObservation =
        when {
            !qualified -> baseline
            count == 3 && baseline.decision == "buy-tokens" ->
                QualifiedHardPolicy.genoaOpening(baseline, view)
            count == 4 && baseline.decision == "purchase-advances" ->
                QualifiedHardPolicy.patronage(baseline, view)
            else -> baseline
        }

    /** The worker honors agreements before making an ordinary choice. Never remap a promise. */
    fun responses(
        observation: BotObservation,
        view: GameView,
        agreementSeat: BotAgreementSeat?,
    ): Map<String, String> {
        val base = baseResponses(observation, view).orEmpty()
        if (!strategy) return base
        if (agreementSeat?.let(BotAgreementDecisions::promisedPlay) != null) return emptyMap()
        val adjustments = StrategyPolicy.responses(observation, view, state.publiclyDiscardedCards)
        if (base.isEmpty()) return adjustments
        if (adjustments.isEmpty()) return base

        // Each strategy adjustment targets the completed predecessor choice, including any
        // December 7 market bid. The browser performs a single lookup on its raw worker choice.
        return (base.keys + adjustments.keys)
            .associateWith { raw ->
                val prior = base[raw] ?: raw
                adjustments[prior] ?: prior
            }
            .filter { (raw, command) -> raw != command }
    }

    private fun baseResponses(
        observation: BotObservation,
        view: GameView,
    ): Map<String, String>? =
        when {
            baseVersion == PURCHASE_VERSION &&
                observation.decision == "purchase-advances" &&
                PurchaseQualification.appliesTo(state) ->
                QualifiedPurchasePolicy.responses(observation, view)
            baseVersion == CARD_SURPLUS_VERSION ->
                CardSurplusQualification.responses(state, view, observation)
            marketBids &&
                observation.decision == "buy-tokens" &&
                MarketBidQualification.includes(state) ->
                MarketBidPolicy.responses(observation, view)
            qualified && count == 4 && observation.decision == "expand" ->
                QualifiedHardPolicy.attackResponses(observation, view)
            else -> null
        }
}
