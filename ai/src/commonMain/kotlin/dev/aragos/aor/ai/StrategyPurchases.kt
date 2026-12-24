package dev.aragos.aor.ai

import dev.aragos.aor.AdvanceCategory
import dev.aragos.aor.AdvanceData
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.Commodity
import dev.aragos.aor.Epoch
import dev.aragos.aor.EventId
import dev.aragos.aor.GameView
import dev.aragos.aor.HolyIndulgence
import dev.aragos.aor.MiseryRules
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PieceSide
import dev.aragos.aor.PlayerEconomy
import dev.aragos.aor.PlayerView

/**
 * Use the acting seat's purchase quotes and only the physical IDs in [publicDiscards] revealed
 * since their last shuffle. Immediately fatal advances remain possible baselines for Hard.
 */
internal fun strategyPurchases(
    observation: BotObservation,
    view: GameView,
    publicDiscards: Set<String>,
): List<StrategyOption> {
    val candidates = observation.purchaseCandidates()
    if (candidates.size < 2) return emptyList()
    val comparison = PurchaseComparison(observation, view)
    val forecast = PurchaseForecast(view, comparison.self, publicDiscards)
    return candidates.map { candidate ->
        val features = comparison.features(candidate)
        StrategyOption(
            command = candidate.command,
            features = forecast.project(features),
            safe = features.quote?.miseryAfter != MiseryStep.CHAOS,
        )
    }
}

/** Forecast stopping after one decision, holding other seats' purchases fixed. */
private class PurchaseForecast(
    private val view: GameView,
    private val self: PlayerView,
    private val publicDiscards: Set<String>,
) {
    private val rivals = view.players.filter { it.id != self.id && it.misery != MiseryStep.CHAOS }
    private val owners = rivals.count { AdvanceId.HOLY_INDULGENCE in it.advances }
    private val grain = grainMarkets()
    private val introductions =
        Epoch.entries
            .filter { it.number > view.currentEpoch }
            .sumOf {
                view.rules.cardsForEpoch(it).size
            }

    private fun grainMarkets(): Int {
        val catalog = checkNotNull(view.catalog) { "Grain forecasts need the public catalog." }
        val markets =
            view.board
                .mapNotNull { province ->
                    val marker = province.marker
                    province.id.takeIf {
                        marker?.owner == self.id && marker.side == PieceSide.COLOURED
                    }
                }
                .toSet()
        return catalog.provinces.count { it.id in markets && Commodity.GRAIN in it.commodities }
    }

    fun project(features: PurchaseFeatures): Map<String, Double> {
        val quote = features.quote
        val owned = if (quote == null) self.advances else self.advances + quote.advance
        val lastTurn = view.endingTriggered || owned.size == AdvanceId.entries.size
        val counts = owned.groupingBy { AdvanceData.definition(it).category }.eachCount()
        val tiers = AdvanceCategory.entries.minOf { counts[it] ?: 0 }
        val misery = quote?.miseryAfter ?: self.misery
        val stabilized = stabilize(misery, self.cash - (quote?.price ?: 0), owned)
        val recovery =
            stabilized.recover(
                tiers,
                view.reliefRatingAvailable + features.reliefRating,
                AdvanceId.ENLIGHTENMENT in owned,
            )
        val opening = opening(AdvanceId.HOLY_INDULGENCE in owned)
        val room = recovery.headroom(opening, AdvanceId.NEW_WORLD in owned)
        return buildMap {
            putAll(features.asMap())
            put(
                "survival.stabilizationSteps",
                (stabilized.misery.ordinal - misery.ordinal).toDouble(),
            )
            put("survival.tiers", tiers.toDouble())
            put("survival.relief", (stabilized.misery.ordinal - recovery.misery.ordinal).toDouble())
            put("survival.headroom", room.toDouble())
            put("survival.forcedChaos", if (stabilized.misery == MiseryStep.CHAOS) 1.0 else 0.0)
            events(counts, AdvanceId.IMPROVED_AGRICULTURE in owned, room, lastTurn)
            economy(features, opening, lastTurn)
        }
    }

    /** Pay in cash when possible. Otherwise the entire charge is paid in misery. */
    private fun stabilize(misery: MiseryStep, cash: Int, owned: Set<AdvanceId>): Resources {
        val cost = PlayerEconomy.stabilizationCost(self.handCount, AdvanceId.MIDDLE_CLASS in owned)
        return if (cash >= cost) {
            Resources(misery, cash - cost.toInt())
        } else {
            Resources(MiseryRules.payDebt(misery, cost), cash)
        }
    }

    private class Resources(val misery: MiseryStep, val cash: Int) {
        /** Buy as many relief spaces as the projected tiers and cash permit. */
        fun recover(tiers: Int, rating: Int, enlightened: Boolean): Resources {
            if (misery == MiseryStep.CHAOS) return this
            var remaining = this
            var available = rating
            repeat(minOf(tiers, misery.ordinal)) {
                val step = PlayerEconomy.reliefStep(remaining.misery, available, enlightened)
                if (step.cashCost > remaining.cash) return remaining
                remaining = Resources(step.to, remaining.cash - step.cashCost)
                available -= step.ratingSpent
            }
            return remaining
        }

        /** Spaces to Chaos after the expansion opening and New World income relief. */
        fun headroom(opening: Opening, newWorld: Boolean): Int {
            val unpaid = maxOf(0, -opening.cashChange - cash)
            val expanded = MiseryRules.payDebt(misery, unpaid.toLong())
            val income = if (newWorld) MiseryRules.shift(expanded, -1) else expanded
            return MiseryStep.CHAOS.ordinal - income.ordinal
        }
    }

    private class Opening(val tokenChange: Int, val cashChange: Int)

    private fun opening(indulgence: Boolean): Opening {
        val difference = if (indulgence) rivals.size - owners else -owners
        val required = HolyIndulgence.TOKENS_PER_RIVAL * difference
        val tokens = required.coerceIn(-self.poolTokens, self.stockTokens)
        return Opening(tokenChange = tokens, cashChange = required - tokens)
    }

    /** Estimate remaining draw rounds without recycling or extra draws, and one new market. */
    private fun MutableMap<String, Double>.economy(
        features: PurchaseFeatures,
        opening: Opening,
        lastTurn: Boolean,
    ) {
        val rounds =
            if (lastTurn) 0.0 else (view.deckRemaining + introductions) / (rivals.size + 1.0)
        val swing =
            if (features.quote?.advance == AdvanceId.HOLY_INDULGENCE) {
                HolyIndulgence.TOKENS_PER_RIVAL.toDouble() * rivals.size
            } else {
                0.0
            }
        val market = if (features.fundedRoutes > 0) view.players.size else 0
        put("economy.indulgenceSwing", swing)
        put("economy.indulgenceFuture", swing * rounds)
        put("economy.tokenChange", opening.tokenChange.toDouble())
        put("economy.cashChange", opening.cashChange.toDouble())
        put("economy.ownerShare", features.rivals.toDouble() / maxOf(1, rivals.size))
        put("economy.futureIncome", features.income * rounds)
        put("economy.marketIncome", market * (1.0 + rounds))
    }

    /** Independent misery shocks from the four events considered by the frozen evaluator. */
    private fun MutableMap<String, Double>.events(
        counts: Map<AdvanceCategory, Int>,
        agriculture: Boolean,
        room: Int,
        lastTurn: Boolean,
    ) {
        val famine = (if (agriculture) 3 else 4) - grain
        val shocks =
            listOf(
                shock(EventId.FAMINE, maxOf(0, famine)),
                shock(EventId.MYSTICISM_ABOUNDS, 4 - (counts[AdvanceCategory.SCIENCE] ?: 0)),
                shock(EventId.REVOLUTIONARY_UPRISINGS, counts[AdvanceCategory.COMMERCE] ?: 0),
                shock(EventId.RELIGIOUS_STRIFE, counts[AdvanceCategory.RELIGION] ?: 0),
            )
        val total = shocks.sum()
        val fatal = if (room == 0) 0 else shocks.count { it >= room }
        put("survival.eventSpaces", total.toDouble())
        put("survival.fatalEvents", fatal.toDouble())
        put("survival.finalExposure", if (lastTurn) maxOf(0, total - room + 1).toDouble() else 0.0)
    }

    private fun shock(event: EventId, spaces: Int): Int {
        if (event == EventId.RELIGIOUS_STRIFE && view.currentEpoch < Epoch.TWO.number) return 0
        return if (event.cardId in publicDiscards) 0 else spaces
    }
}
