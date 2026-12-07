package dev.aragos.aor.ai

import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.TokenPurchaseOfferView
import kotlin.math.abs

/** Prices the expansion opportunities the acting seat could fund with each legal token bid. */
object MarketBidPolicy {
    private data class Market(
        val destination: ProvinceId,
        val commitment: Int,
        val overseas: Boolean,
        val value: Double,
    ) {
        val valuePerToken: Double = value / commitment
    }

    private data class Portfolio(val value: Double, val remaining: Int, val markers: Int)

    private data class Bid(
        val quote: TokenPurchaseOfferView,
        val command: String,
        val portfolio: Portfolio,
        val orderCost: Double,
    ) {
        /** Opportunity in dollars after purchase, deviation, reserve-token and initiative costs. */
        fun utility(distance: Long): Double =
            portfolio.value - quote.cost - 0.55 * distance + 0.5 * minOf(6, portfolio.remaining) -
                orderCost
    }

    /**
     * Maps a selected baseline command to its replacement when the projected improvement reaches
     * 0.75 dollars. Missing keys retain the baseline. Each response uses the same seat-visible
     * snapshot and respects the offered command list, including any upstream restrictions.
     */
    fun responses(observation: BotObservation, view: GameView): Map<String, String> {
        if (observation.decision != "buy-tokens") return emptyMap()
        val forecast = view.expansionForecast ?: return emptyMap()
        val actor = PlayerId(observation.playerId)
        val self = view.players.single { it.id == actor }
        if (self.stockMarkers == 0) return emptyMap()
        val marketValues = BotEconomicProjection(view, actor).bidMarketValues()
        val markets = buildList {
            for (p in forecast.peacefulMarkets) {
                add(
                    Market(
                        p.destination,
                        p.requiredTokens,
                        p.usesOverseasSlot,
                        marketValues[p.destination] ?: 0.0,
                    )
                )
            }
            for (p in forecast.contestedMarkets) {
                add(
                    Market(
                        p.destination,
                        p.requiredTokens,
                        p.usesOverseasSlot,
                        marketValues[p.destination] ?: 0.0,
                    )
                )
            }
        }
            .filter { it.valuePerToken >= 1.8 }
            .sortedWith(
                compareByDescending<Market> { it.valuePerToken }.thenBy { it.destination.value }
            )
        if (markets.isEmpty()) return emptyMap()
        val candidates = observation.candidates.map(BotCandidate::command).toSet()
        val quotes = view.tokenPurchaseOffers.filter { "buy-tokens ${it.amount}" in candidates }
        val portfolios =
            quotes
                .map { it.poolAfter }
                .distinct()
                .associateWith { pool ->
                    portfolio(markets, pool, self.stockMarkers, forecast.overseasSlots)
                }
        val priorRivalBids =
            view.pastTokenPurchases.lastOrNull().orEmpty().filterKeys { it != actor }.values
        val bids = quotes.map { quote ->
            val later =
                0.5 *
                    (priorRivalBids.count { quote.amount > it } -
                        priorRivalBids.count { quote.amount < it })
            Bid(
                quote,
                "buy-tokens ${quote.amount}",
                checkNotNull(portfolios[quote.poolAfter]) { "A quoted pool requires a portfolio." },
                orderCost = 1.2 * later,
            )
        }
        val stabilization =
            checkNotNull(view.stabilizationCost) { "A token bid requires its stabilization quote." }
        return buildMap {
            for (baseline in bids) {
                val reserve = minOf(baseline.quote.cashAfter, 8 + minOf(30L, stabilization).toInt())
                val replacement = replacement(baseline, bids, reserve)
                if (replacement.command != baseline.command)
                    put(baseline.command, replacement.command)
            }
        }
    }

    /**
     * Earlier ranked markets consume shared markers, overseas slots and the available token pool.
     */
    private fun portfolio(
        markets: List<Market>,
        pool: Int,
        markerStock: Int,
        overseasSlots: Int,
    ): Portfolio {
        var remaining = pool
        var slots = overseasSlots
        var markers = 0
        var value = 0.0
        for (market in markets) {
            if (markers == markerStock) break
            if (market.commitment > remaining || market.overseas && slots == 0) continue
            remaining -= market.commitment
            if (market.overseas) slots--
            value += market.value / (1.0 + 0.45 * markers)
            markers++
        }
        return Portfolio(value, remaining, markers)
    }

    private fun replacement(baseline: Bid, bids: List<Bid>, reserve: Int): Bid {
        val normalValue = baseline.utility(0)
        var best = baseline
        var bestValue = normalValue
        for (bid in bids) {
            val distance = abs(bid.quote.amount.toLong() - baseline.quote.amount)
            if (bid.quote.amount < 0 || distance > 14 || bid.quote.cashAfter < reserve) continue
            val value = bid.utility(distance)
            if (value > bestValue) {
                best = bid
                bestValue = value
            }
        }
        return if (best.portfolio.markers > 0 && bestValue - normalValue >= 0.75) best else baseline
    }
}
