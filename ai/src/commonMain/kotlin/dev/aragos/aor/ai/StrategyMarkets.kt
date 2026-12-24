package dev.aragos.aor.ai

import dev.aragos.aor.AdvanceCredit
import dev.aragos.aor.AdvanceData
import dev.aragos.aor.AdvanceDefinition
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.AdvancePurchases
import dev.aragos.aor.AdvanceQuote
import dev.aragos.aor.CardChoiceKind
import dev.aragos.aor.CardChoiceView
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerEconomy
import dev.aragos.aor.PlayerId
import dev.aragos.aor.Stage
import dev.aragos.aor.TokenPurchaseOfferView

/** Signed token bids in the campaign's economic units, restricted to the acting seat's slate. */
internal fun strategyBids(observation: BotObservation, view: GameView): List<StrategyOption> {
    if (observation.candidates.size < 2) return emptyList()
    val offers = view.tokenPurchaseOffers.associateBy { "buy-tokens ${it.amount}" }
    val bids =
        observation.candidates.sortedBy(BotCandidate::command).map { candidate ->
            val quote = checkNotNull(offers[candidate.command]) { "A token bid needs its quote." }
            StrategyBid(candidate, quote)
        }
    val portfolios = bids.associate { it.quote.poolAfter to it.value }
    val budget = StrategyBudget(observation, view)
    val prior =
        view.pastTokenPurchases.flatMap { turn ->
            turn.filterKeys { it != budget.self.id }.values
        }
    val late = observation.context["endgame"] ?: 0.0
    return bids.map { bid ->
        val previous = portfolios[bid.quote.poolAfter - 1] ?: bid.value
        bid.option(budget, prior, late, bid.value - previous)
    }
}

private class StrategyBid(
    private val candidate: BotCandidate,
    val quote: TokenPurchaseOfferView,
) {
    private fun metric(key: String): Double =
        checkNotNull(candidate.features[key]) { "A token bid requires the projected feature $key." }

    private val held = metric(BotTokenPlanFeature.HELD_COMMODITY.key)
    private val publicExposure = metric(BotTokenPlanFeature.PUBLIC_COMMODITY.key)
    private val income = metric(BotTokenPlanFeature.INCOME.key)

    /** Preserve the original scaling and order of operations on the clipped plan features. */
    val value = 100 * held + 30 * publicExposure + 320 * income

    private fun earlierThan(prior: List<Int>): Double {
        if (prior.isEmpty()) return 0.0
        return prior.sumOf { bid ->
            when {
                quote.amount < bid -> 1.0
                quote.amount == bid -> 0.5
                else -> 0.0
            }
        } / prior.size
    }

    fun option(
        budget: StrategyBudget,
        prior: List<Int>,
        late: Double,
        marginalValue: Double,
    ): StrategyOption {
        val earlier = earlierThan(prior)
        val features =
            mapOf(
                "amount" to quote.amount.toDouble(),
                "cost" to quote.cost.toDouble(),
                "received" to quote.tokensReceived.toDouble(),
                "cashShare" to quote.cost.toDouble() / maxOf(1, budget.self.cash),
                "reserveGap" to maxOf(0L, budget.reserve - quote.cashAfter).toDouble(),
                "lostPurchases" to budget.before - budget.affordable(quote.cashAfter.toLong()),
                "earlier" to earlier,
                "lateOrder" to earlier * late,
                "lateSpend" to quote.cost * late,
                "peaceful" to 10 * metric("planning.tokenValue.v1.affordablePeaceful"),
                "contested" to 10 * metric("planning.tokenValue.v1.affordableContested"),
                "marginalValue" to marginalValue,
                "heldCommodity" to 100 * held,
                "publicCommodity" to 200 * publicExposure,
                "income" to 100 * income,
                "interest" to 100 * metric(BotTokenPlanFeature.INTEREST.key),
                "unused" to 32 * metric(BotTokenPlanFeature.UNCOMMITTED_TOKENS.key),
            )
        return StrategyOption(candidate.command, features)
    }
}

/** Only pass and an authorized commodity choice can replace one another. */
internal fun strategyCommodities(
    observation: BotObservation,
    view: GameView,
): List<StrategyOption> {
    val choices =
        view.cardOffers
            .flatMap { it.choices }
            .filter { it.kind == CardChoiceKind.COMMODITY && it.command != null }
            .associateBy(CardChoiceView::command)
    val candidates =
        observation.candidates
            .filter { it.command == "pass" || it.command in choices }
            .sortedBy(BotCandidate::command)
    if (candidates.size < 2) return emptyList()
    val sale = StrategySale(observation, view)
    return candidates.map { candidate ->
        if (candidate.command == "pass") {
            StrategyOption("pass", mapOf("sell" to 0.0))
        } else {
            val choice = checkNotNull(choices[candidate.command]) { "Missing commodity choice." }
            sale.option(candidate, choice)
        }
    }
}

private class StrategySale(observation: BotObservation, view: GameView) {
    private val budget = StrategyBudget(observation, view)
    private val self = budget.self
    private val last = view.stage == Stage.FINAL_CARD_PLAY
    private val saved =
        if (last) {
            0L
        } else {
            budget.reserve -
                PlayerEconomy.stabilizationCost(
                    self.handCount - 1,
                    AdvanceId.MIDDLE_CLASS in self.advances,
                )
        }
    private val leaders: Set<PlayerId> = run {
        val rivals = view.scores.filter { it.player != self.id && it.total != null }
        val best = rivals.mapNotNull { it.total }.maxOrNull()
        rivals.filter { it.total == best }.map { it.player }.toSet()
    }

    fun option(candidate: BotCandidate, choice: CardChoiceView): StrategyOption {
        val payouts = choice.cashChanges
        val own = payouts.filter { it.player == self.id }.sumOf { it.after - it.before }
        val rivals = payouts.filter { it.player != self.id }
        val leader = rivals.filter { it.player in leaders }.maxOfOrNull { it.after - it.before }
        val gap = maxOf(0L, budget.reserve - self.cash)
        val cashGain = own + saved
        val features =
            mapOf(
                "sell" to 1.0,
                "payout" to own.toDouble(),
                "rivalPayout" to rivals.sumOf { it.after - it.before }.toDouble(),
                "maxRival" to (rivals.maxOfOrNull { it.after - it.before } ?: 0).toDouble(),
                "leaderPayout" to (leader ?: 0).toDouble(),
                "growthForegone" to -candidate.projection(BotEconomicFeature.REACHABLE_RETENTION),
                "futureMatch" to
                    -candidate.projection(BotEconomicFeature.REACHABLE_COMMODITY_OPTION),
                "reserveSaved" to saved.toDouble(),
                "reserveRecovered" to if (last) 0.0 else minOf(cashGain, gap).toDouble(),
                "fundedPurchases" to budget.affordable(self.cash + cashGain) - budget.before,
            )
        return StrategyOption(candidate.command, features)
    }

    private fun BotCandidate.projection(feature: BotEconomicFeature): Double =
        features[feature.key] ?: 0.0
}

/** Number of independently affordable advances after setting aside stabilization cash. */
private class StrategyBudget(observation: BotObservation, view: GameView) {
    val self = view.players.single { it.id.value == observation.playerId }
    val reserve = checkNotNull(view.stabilizationCost) { "Expected a stabilization quote." }
    private val prices =
        if (view.stage == Stage.FINAL_CARD_PLAY) emptyList() else advancePrices(view)
    val before = affordable(self.cash.toLong())

    fun affordable(cash: Long): Double = prices.count { it <= cash - reserve }.toDouble()

    /** Before purchases every held category credit applies. Prefer any published leader quote. */
    private fun advancePrices(view: GameView): List<Int> {
        val owned = self.advances
        val quotes = view.advanceOffers.associateBy { it.advance }
        val credits =
            owned.map(AdvanceData::definition).filter { it.credit > 0 }.groupBy { it.category }
        return AdvanceId.entries
            .filterNot { it in owned }
            .map(AdvanceData::definition)
            .filter {
                owned.containsAll(it.prerequisites) && it.category != view.effects.papalCategory
            }
            .map { advance ->
                quotes[advance.id]?.priceBreakdown?.price
                    ?: standingPrice(advance, credits[advance.category].orEmpty())
            }
    }

    private fun standingPrice(advance: AdvanceDefinition, credits: List<AdvanceDefinition>): Int =
        AdvanceQuote(
                advance = advance.id,
                baseCost = advance.cost,
                advanceCredits = credits.map { AdvanceCredit(it.id, it.credit) },
                institutionalResearchCredit =
                    AdvancePurchases.institutionalResearchCredit(
                        advance.id,
                        AdvanceId.INSTITUTIONAL_RESEARCH in self.advances,
                    ),
                leaders = emptyList(),
                miseryBefore = self.misery,
                miseryAfter = self.misery,
            )
            .price
}
