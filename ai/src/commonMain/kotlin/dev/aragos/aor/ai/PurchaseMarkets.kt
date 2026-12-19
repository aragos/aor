package dev.aragos.aor.ai

import dev.aragos.aor.AdvanceId
import dev.aragos.aor.AdvancePurchases
import dev.aragos.aor.BoardPlayerProfile
import dev.aragos.aor.BoardRulesContext
import dev.aragos.aor.BoardState
import dev.aragos.aor.CatalogConfiguration
import dev.aragos.aor.CatalogVersion
import dev.aragos.aor.ExpansionForecastView
import dev.aragos.aor.GameView
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PlacementPlan
import dev.aragos.aor.PlayerView
import dev.aragos.aor.ProvinceDefinition
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.ProvincePieces
import dev.aragos.aor.ProvinceView
import dev.aragos.aor.TokenHolding
import kotlinx.collections.immutable.toPersistentMap

/** Newly reachable empty markets, individually fundable subset, and best base value per token. */
internal class MarketAccess(val opened: Int = 0, val funded: Int = 0, val best: Double = 0.0)

/** A single acting seat's public board before purchases change its shipping or overland access. */
internal class PurchaseMarkets(view: GameView, private val self: PlayerView) {
    private val catalog = checkNotNull(view.catalog) { "Market forecasts need the public catalog." }
    private val configuration =
        CatalogConfiguration(
            view.players.size,
            view.rules,
            CatalogVersion.fromWire(catalog.dataVersion),
        )
    private val board =
        BoardRulesContext(
            configuration,
            BoardState(
                view.board.associate { it.id to it.pieces() }.toPersistentMap(),
                configuration.map,
            ),
            view.players.associate { it.id to it.profile() },
        )
    private val closed =
        configuration.provinces.filter {
            !it.isSatellite && it.id !in board.board.pieces && !board.reachable(it)
        }

    /** Each market is priced separately, before later adjustments to the expansion pool. */
    fun access(advance: AdvanceId, owned: Set<AdvanceId>): MarketAccess {
        if (closed.isEmpty()) return MarketAccess()
        val after =
            board
                .player(self.id)
                .copy(
                    advances = owned,
                    ships = AdvancePurchases.shipsAfterPurchase(advance, self.ships),
                )
        val forecast = board.copy(players = board.players + (self.id to after))
        val opened = closed.filter { forecast.reachable(it) }
        val funded = opened.filter { it.marketNumber <= self.poolTokens }
        val best = funded.maxOfOrNull { market ->
            val value =
                catalog.commodities.filter { it.id in market.commodities }.sumOf { it.baseValue }
            value.toDouble() / market.marketNumber
        }
        return MarketAccess(opened.size, funded.size, best ?: 0.0)
    }

    private fun BoardRulesContext.reachable(market: ProvinceDefinition): Boolean =
        ExpansionForecastView.plan(this, self.id, market.id, market.marketNumber) is
            PlacementPlan.Peaceful

    private fun PlayerView.profile() =
        BoardPlayerProfile(
            id,
            ProvinceId(checkNotNull(capital) { "Every seat has a capital by the purchase phase." }),
            advances,
            ships,
            chaos = misery == MiseryStep.CHAOS,
        )

    private fun ProvinceView.pieces(): ProvincePieces {
        marker?.let {
            return ProvincePieces.Marker(it.owner, it.side)
        }
        val holdings = tokens.associate { it.owner to TokenHolding(it.coloured, it.white) }
        return ProvincePieces.Tokens(holdings.toPersistentMap())
    }
}
