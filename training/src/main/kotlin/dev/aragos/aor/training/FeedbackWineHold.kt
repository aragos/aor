package dev.aragos.aor.training

import dev.aragos.aor.Commodity
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotObservation

/** Hold an early low-paying Wine card when public reach supports a substantially larger payout. */
internal object FeedbackWineHold {
    fun filter(observation: BotObservation, view: GameView): BotObservation {
        if (
            observation.decision != "play-cards" ||
                (view.turnNumber ?: 0) !in 1..2 ||
                observation.availableCash < 25 ||
                view.endingTriggered ||
                view.hand.size > 4
        ) {
            return observation
        }
        val actor = PlayerId(observation.playerId)
        val byCommand = observation.candidates.associateBy { it.command }
        val nextTurnGrowth = nextLandMarket(view, actor)
        val excluded =
            view.cardOffers
                .filter { offer ->
                    val wine = "play ${offer.reference} commodity wine"
                    val candidate = byCommand[wine] ?: return@filter false
                    val growth =
                        maxOf(
                            nextTurnGrowth,
                            -(candidate.features[BotEconomicFeature.REACHABLE_RETENTION.key]
                                ?: 0.0),
                        )
                    val payout =
                        offer.choices.maxOfOrNull { choice ->
                            choice.cashChanges
                                .filter { it.player == actor }
                                .sumOf { it.after - it.before }
                        } ?: 0
                    payout <= 15 && growth >= payout + 10
                }
                .flatMap { offer -> offer.choices.mapNotNull { it.command } }
                .toSet()
        if (excluded.isEmpty()) return observation
        return observation.copy(
            candidates = observation.candidates.filterNot { it.command in excluded },
            leaderPlanning =
                observation.leaderPlanning?.let { planning ->
                    planning.copy(cashCards = planning.cashCards - excluded)
                },
        )
    }

    private fun nextLandMarket(view: GameView, actor: PlayerId): Double {
        val self = view.players.single { it.id == actor }
        if (self.stockMarkers < 2) return 0.0
        val catalog = view.catalog ?: return 0.0
        val first =
            view.expansionForecast
                ?.peacefulMarkets
                .orEmpty()
                .filter {
                    !it.shipping && it.requiredTokens <= self.poolTokens
                }
                .map { it.destination }
                .toSet()
        val next =
            catalog.landBorders
                .flatMap { edge ->
                    listOfNotNull(
                        edge.first.takeIf { edge.second in first },
                        edge.second.takeIf { edge.first in first },
                    )
                }
                .toSet()
        val occupied = view.board.map { it.id }.toSet()
        val reachable =
            catalog.provinces.any { province ->
                province.id in next &&
                    province.id !in occupied &&
                    !province.isSatellite &&
                    Commodity.WINE in province.commodities &&
                    province.access.all { it.isSatisfiedBy(self.advances) }
            }
        if (!reachable) return 0.0
        val base = catalog.commodities.single { it.id == Commodity.WINE }.baseValue
        val owned =
            catalog.provinces.count { province ->
                Commodity.WINE in province.commodities &&
                    view.board.any { it.id == province.id && it.marker?.owner == actor }
            }
        return (base * (2 * owned + 1)).toDouble()
    }
}
