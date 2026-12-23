package dev.aragos.aor.ai

import dev.aragos.aor.AdvanceData
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.AdvanceOfferView
import dev.aragos.aor.AdvancePurchases
import dev.aragos.aor.AdvanceQuote
import dev.aragos.aor.GameView
import dev.aragos.aor.LeaderRules
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PlayerEconomy

/** Frozen purchase-v1 evaluator from the December 18 independent purchase study. */
object QualifiedPurchasePolicy {
    /**
     * Price each offered advance or pass against each possible Hard choice. Missing keys preserve
     * Hard, including all patronage commands. Resolve positive ties by canonical command order.
     */
    fun responses(observation: BotObservation, view: GameView): Map<String, String> {
        if (observation.decision != "purchase-advances") return emptyMap()
        val candidates = observation.purchaseCandidates()
        if (candidates.size < 2) return emptyMap()
        val projection = PurchaseComparison(observation, view)
        val choices = candidates.associate { it.command to projection.features(it) }
        return buildMap {
            for ((hard, baseline) in choices) {
                var best = 0.0
                for ((command, option) in choices) {
                    val gain = option.gainOver(baseline)
                    if (gain > best) {
                        best = gain
                        put(hard, command)
                    }
                }
            }
        }
    }
}

/** Patronage stays with Hard. Lexical order resolves ties between positive alternatives. */
internal fun BotObservation.purchaseCandidates(): List<BotCandidate> =
    candidates
        .filter { it.family == "advance" || it.command == "pass" }
        .sortedBy(BotCandidate::command)

/** Current authorized quotes only. Recompute after every accepted purchase. */
internal class PurchaseComparison(
    private val observation: BotObservation,
    private val view: GameView,
) {
    val self = view.players.single { it.id.value == observation.playerId }
    private val quotes = view.advanceOffers.associateBy(AdvanceOfferView::advance)
    private val remaining = 1.0 - (observation.context["endgame"] ?: 0.0)
    private val priority = 1.0 - view.turnOrder.indexOf(self.id) / (view.players.size - 1.0)
    private val markets by lazy { PurchaseMarkets(view, self) }

    fun features(candidate: BotCandidate): PurchaseFeatures {
        if (candidate.command == "pass") return PurchaseFeatures(quote = null)
        val advance =
            checkNotNull(observation.advancePlanning?.steps[candidate.command]?.advance) {
                "An advance candidate requires its projected purchase step."
            }
        val quote =
            checkNotNull(quotes[advance]?.priceBreakdown) {
                "An offered purchase requires its price breakdown."
            }
        val owned = self.advances + advance
        val cashAfter = self.cash - quote.price
        val reserve = stabilization(owned)
        val chaos = quote.miseryAfter == MiseryStep.CHAOS
        val next = if (chaos) Followups() else followups(owned, cashAfter, reserve)
        val access =
            if (!chaos && self.stockMarkers > 0 && candidate.metric("reach") > 0) {
                markets.access(advance, owned)
            } else MarketAccess()
        val price = quote.price.toDouble()
        val definition = AdvanceData.definition(advance)
        val otherCredit = quote.categoryCredit + quote.institutionalResearchCredit
        val rivals =
            view.players.count {
                it.id != self.id && it.misery != MiseryStep.CHAOS && advance in it.advances
            }
        val before = checkNotNull(self.misery.value) { "A buyer must still be active." }
        return PurchaseFeatures(
            quote = quote,
            cashShare = price / maxOf(1, self.cash),
            earlyRoutes = priority * access.funded,
            followups = next.affordable,
            fundedRoutes = access.funded,
            futureCredit = definition.credit * remaining,
            handExposure = self.handCount * price / maxOf(1, self.cash),
            income =
                candidate.metric("income") +
                    candidate.metric("planning.advanceIncomeCorrection") +
                    candidate.metric("planning.foregoneInterest"),
            lateSpend = price * (1.0 - remaining),
            leaderCredit = maxOf(0, quote.effectiveDiscount - otherCredit),
            military = candidate.metric("military"),
            misery = (quote.miseryAfter.value ?: before) - before,
            reliefRating = definition.miseryRelief,
            reliefTier = candidate.metric("planning.reliefTier"),
            reserveGap = maxOf(0L, reserve - cashAfter).toDouble(),
            rivals = rivals,
            routeValue = access.best,
            routes = access.opened,
            savings = next.savings,
            unlocked = next.unlocked,
        )
    }

    private fun BotCandidate.metric(key: String) = features[key] ?: 0.0

    private fun stabilization(owned: Set<AdvanceId>): Long =
        PlayerEconomy.stabilizationCost(self.handCount, AdvanceId.MIDDLE_CLASS in owned)

    private class Followups(val affordable: Int = 0, val unlocked: Int = 0, val savings: Int = 0)

    /** Count subsequent purchases that leave enough cash for stabilization, one at a time. */
    private fun followups(owned: Set<AdvanceId>, cashAfter: Int, reserve: Long): Followups {
        var affordable = 0
        var unlocked = 0
        var savings = 0
        for (offer in view.advanceOffers) {
            if (offer.advance in owned) continue
            val definition = AdvanceData.definition(offer.advance)
            if (!owned.containsAll(definition.prerequisites)) continue
            if (view.effects.papalCategory == definition.category) continue
            val required =
                if (offer.advance == AdvanceId.MIDDLE_CLASS) stabilization(owned + offer.advance)
                else reserve
            val quote =
                checkNotNull(offer.priceBreakdown) {
                    "A potential follow-up purchase requires its price breakdown."
                }
            val price = quote.nextPrice(owned)
            if (cashAfter - price < required) continue
            affordable++
            if (
                !self.advances.containsAll(definition.prerequisites) ||
                    cashAfter - quote.price < required
            ) {
                unlocked++
            }
            savings = maxOf(savings, quote.price - price)
        }
        return Followups(affordable, unlocked, savings)
    }

    /** Category credits stay frozen, but Institutional Research and Written Record apply now. */
    private fun AdvanceQuote.nextPrice(owned: Set<AdvanceId>): Int {
        val research =
            AdvancePurchases.institutionalResearchCredit(
                advance,
                AdvanceId.INSTITUTIONAL_RESEARCH in owned,
            )
        val bonus = LeaderRules.writtenRecordBonus(owned)
        if (
            research == institutionalResearchCredit &&
                leaders.all { it.writtenRecordBonus == bonus }
        ) {
            return price
        }
        return copy(
                institutionalResearchCredit = research,
                leaders = leaders.map { it.copy(writtenRecordBonus = bonus) },
            )
            .price
    }
}
