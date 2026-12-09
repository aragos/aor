package dev.aragos.aor.training

import dev.aragos.aor.GameView
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotObservation

/** Estimates the ordinary income an active rival loses if its marker is captured. */
internal object RivalMarketIncome {
    const val feature = "planning.rivalMarketIncomeLost"
    const val overseasFeature = "planning.concentratedOverseasIncomeLost"

    fun project(
        view: GameView,
        observation: BotObservation,
        ordinaryIncome: Boolean = true,
        concentratedOverseasIncome: Boolean = false,
    ): BotObservation {
        val markerIncome = BotEconomicFeature.MARKET_MARKER_INCOME.key
        if (observation.candidates.none { markerIncome in it.features }) return observation
        val rivals =
            view.players
                .filter { it.id.value != observation.playerId && it.misery != MiseryStep.CHAOS }
                .map { it.id }
                .toSet()
        val defended =
            view.board.mapNotNull { province ->
                val owner = province.marker?.owner ?: return@mapNotNull null
                if (owner in rivals) province.id to owner else null
            }
        if (defended.isEmpty()) return observation
        val targets = defended.map { (province, _) -> "province.$province" }.toSet()
        val concentrated =
            if (concentratedOverseasIncome) {
                view
                    .overseasConcentration(PlayerId(observation.playerId))
                    .values
                    .flatten()
                    .map { "province.${it.id}" }
                    .toSet()
            } else emptySet()

        return observation.copy(
            candidates =
                observation.candidates.map { candidate ->
                    // Ordinary income adds the same amount per marker for each seat. The existing
                    // estimate already includes the chance of completing the capture.
                    val income = candidate.features[markerIncome] ?: 0.0
                    if (income <= 0.0 || candidate.group !in targets) return@map candidate
                    val estimate = buildMap {
                        if (ordinaryIncome) put(feature, income)
                        if (candidate.group in concentrated) put(overseasFeature, income)
                    }
                    if (estimate.isEmpty()) candidate
                    else candidate.copy(features = candidate.features + estimate)
                }
        )
    }
}
