package dev.aragos.aor.training

import dev.aragos.aor.EconomyTables
import dev.aragos.aor.Entry
import dev.aragos.aor.ExpansionBonusPlayerView
import dev.aragos.aor.ExpansionBonusView
import dev.aragos.aor.GameOutcome
import dev.aragos.aor.GameState
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.Stage
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotObservation

/** An experimental estimate of how an authorized placement helps earn the turn's bonus card. */
internal object ExpansionBonusTrial {
    const val feature = "planning.expansionBonusCard"

    /** The bonus draw precedes Income bookkeeping. Shortage draws follow both Income rolls. */
    fun earnedDraw(state: GameState, entry: Entry, seat: Int): Boolean =
        entry is GameOutcome.Draw &&
            state.stage == Stage.INCOME &&
            !state.flow.phaseBookkeepingApplied &&
            entry.player == state.playerIds[seat]

    fun project(
        view: GameView,
        bonus: ExpansionBonusView,
        observation: BotObservation,
    ): BotObservation {
        if (view.currentEpoch == 3 && view.deckRemaining == 0) return observation
        val markerIncome = BotEconomicFeature.MARKET_MARKER_INCOME.key
        if (observation.candidates.none { markerIncome in it.features }) return observation
        val actor = PlayerId(observation.playerId)
        val position = bonus.players.indexOfFirst { it.player == actor }
        if (position < 0) return observation
        val subject = bonus.players[position]
        val later = bonus.players.drop(position + 1).map(ExpansionBonusPlayerView::player).toSet()
        val canStillBuild =
            view.players.any {
                it.id in later && it.poolAvailable && it.poolTokens > 0 && it.stockMarkers > 0
            }
        val offers = view.expansionOffers.associateBy { it.destination }
        val before = value(subject.eligibleMarkers - minimumToLead(bonus, position), canStillBuild)
        return observation.copy(
            candidates =
                observation.candidates.map { candidate ->
                    if (markerIncome !in candidate.features) return@map candidate
                    val destination = ProvinceId(candidate.command.substringAfterLast(' '))
                    val offer = offers[destination] ?: return@map candidate
                    if (!offer.uncertain && destination in bonus.excludedRebuilds)
                        return@map candidate
                    val defender = bonus.eligibleMarkers[destination]
                    val target = minimumToLead(bonus, position, defender)
                    val after = value(subject.eligibleMarkers + 1 - target, canStillBuild)
                    val chance = if (offer.uncertain) offer.competitionWinProbability ?: .5 else 1.0
                    val gain = (after - before) * chance * EconomyTables.cardPurchaseCost
                    if (gain <= 0) candidate
                    else candidate.copy(features = candidate.features + (feature to gain))
                }
        )
    }

    /** Earlier seats win equal marker counts. A captured eligible enemy marker stops counting. */
    private fun minimumToLead(
        bonus: ExpansionBonusView,
        position: Int,
        defender: PlayerId? = null,
    ): Int =
        bonus.players.withIndex().maxOf { (index, player) ->
            if (index == position) 1
            else {
                val remaining = player.eligibleMarkers - if (player.player == defender) 1 else 0
                remaining + if (index < position) 1 else 0
            }
        }

    /** Diminishing value for extending a public lead while later rivals can still build. */
    private fun value(margin: Int, canStillBuild: Boolean): Double {
        if (!canStillBuild) return if (margin >= 0) 1.0 else 0.0
        return when {
            margin < -1 -> 0.0
            margin == -1 -> .25
            margin == 0 -> .60
            margin == 1 -> .85
            else -> 1.0
        }
    }
}
