package dev.aragos.aor.training

import dev.aragos.aor.GameView
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PieceSide
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PlayerView
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotObservation

/** Estimates which new mainland markers active rivals could contest through direct land access. */
internal object LandMarketExposure {
    const val thisTurn = "planning.laterLandContestIncome"
    const val nextTurn = "planning.nextTurnLandContestIncome"

    fun project(
        view: GameView,
        observation: BotObservation,
        includeThisTurn: Boolean = true,
        includeNextTurn: Boolean = false,
    ): BotObservation {
        val income = BotEconomicFeature.MARKET_MARKER_INCOME.key
        if (observation.candidates.none { income in it.features }) return observation
        val actor = PlayerId(observation.playerId)
        val thisTurnMarkets =
            if (includeThisTurn) {
                val later = view.turnOrder.dropWhile { it != actor }.drop(1).toSet()
                val rivals =
                    view.players.filter {
                        it.id in later &&
                            it.poolAvailable &&
                            it.poolTokens > 0 &&
                            it.stockMarkers > 0
                    }
                exposedMarkets(view, rivals, afterIncome = false)
            } else emptySet()
        val nextTurnMarkets =
            if (
                includeNextTurn &&
                    !view.endingTriggered &&
                    (view.currentEpoch < 3 || view.deckRemaining > 0)
            ) {
                val rivals =
                    view.players.filter {
                        it.id != actor && it.misery != MiseryStep.CHAOS && it.stockMarkers > 0
                    }
                exposedMarkets(view, rivals, afterIncome = true)
            } else emptySet()
        if (thisTurnMarkets.isEmpty() && nextTurnMarkets.isEmpty()) return observation
        return observation.copy(
            candidates =
                observation.candidates.map { candidate ->
                    val value = candidate.features[income] ?: return@map candidate
                    val costs = buildMap {
                        if (candidate.group in thisTurnMarkets) put(thisTurn, value)
                        if (candidate.group in nextTurnMarkets) put(nextTurn, value)
                    }
                    if (costs.isEmpty()) candidate
                    else candidate.copy(features = candidate.features + costs)
                }
        )
    }

    /** Uses the unmodified token cost for attacking a marker in a non-capital. */
    private fun exposedMarkets(
        view: GameView,
        players: List<PlayerView>,
        afterIncome: Boolean,
    ): Set<String> {
        if (players.isEmpty()) return emptySet()
        val catalog = view.catalog ?: return emptySet()
        val rivals = players.associateBy(PlayerView::id)
        val bases =
            buildMap<ProvinceId, MutableSet<PlayerId>> {
                for ((id, rival) in rivals) {
                    val capital = rival.capital ?: continue
                    getOrPut(ProvinceId(capital), ::mutableSetOf).add(id)
                }
                for (province in view.board) {
                    val marker = province.marker
                    if (
                        marker != null &&
                            marker.owner in rivals &&
                            (afterIncome || marker.side == PieceSide.COLOURED)
                    ) {
                        getOrPut(province.id, ::mutableSetOf).add(marker.owner)
                    }
                    for (token in province.tokens) {
                        if (
                            token.owner in rivals &&
                                (token.coloured > 0 || afterIncome && token.white > 0)
                        ) {
                            getOrPut(province.id, ::mutableSetOf).add(token.owner)
                        }
                    }
                }
            }
        val adjacent =
            buildMap<ProvinceId, MutableSet<PlayerId>> {
                for ((first, second) in catalog.landBorders) {
                    bases[first]?.let { getOrPut(second, ::mutableSetOf).addAll(it) }
                    bases[second]?.let { getOrPut(first, ::mutableSetOf).addAll(it) }
                }
            }
        return catalog.provinces
            .mapNotNull { province ->
                if (province.isSatellite || province.capital != null || province.overseas != null) {
                    return@mapNotNull null
                }
                val reachable =
                    adjacent[province.id].orEmpty().any { id ->
                        val rival = rivals[id] ?: return@any false
                        val tokens = rival.poolTokens + if (afterIncome) rival.stockTokens else 0
                        tokens >= 2 * province.marketNumber &&
                            province.access.all { it.isSatisfiedBy(rival.advances) }
                    }
                province.messageId.takeIf { reachable }
            }
            .toSet()
    }
}
