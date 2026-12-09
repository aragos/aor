package dev.aragos.aor.training

import dev.aragos.aor.CardChoiceView
import dev.aragos.aor.Commodity
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.Stage
import dev.aragos.aor.ai.BotObservation

/** Penalizes a commodity payout advantage to a rival already established in one overseas region. */
internal object OverseasPayoutPressure {
    const val feature = "planning.concentratedOverseasPayout"

    fun project(view: GameView, observation: BotObservation): BotObservation {
        if (view.stage != Stage.PLAY_CARDS) return observation
        val actor = PlayerId(observation.playerId)
        val holdings = view.overseasConcentration(actor)
        if (holdings.isEmpty()) return observation
        val producers = holdings.mapValues { (_, markets) ->
            markets.flatMap { it.commodities }.toSet()
        }
        val pressures = buildMap {
            for (offer in view.cardOffers) {
                if (offer.commodities.isEmpty()) continue
                for (choice in offer.choices) {
                    val command = choice.command ?: continue
                    val commodity =
                        offer.commodities.firstOrNull { it.name == choice.value }
                            ?: offer.commodities.singleOrNull()
                            ?: continue
                    val excess = rivalAdvantage(choice, actor, commodity, producers)
                    if (excess > 0) put(command, -excess.toDouble())
                }
            }
        }
        if (pressures.isEmpty()) return observation
        return observation.copy(
            candidates =
                observation.candidates.map { candidate ->
                    val pressure = pressures[candidate.command] ?: return@map candidate
                    candidate.copy(features = candidate.features + (feature to pressure))
                }
        )
    }

    private fun rivalAdvantage(
        choice: CardChoiceView,
        actor: PlayerId,
        commodity: Commodity,
        producers: Map<PlayerId, Set<Commodity>>,
    ): Int {
        val own = choice.cashChanges.firstOrNull { it.player == actor }
        val ownGain = if (own == null) 0 else own.after - own.before
        val rivalGain =
            choice.cashChanges
                .filter { commodity in producers[it.player].orEmpty() }
                .maxOfOrNull { it.after - it.before } ?: return 0
        return (rivalGain - ownGain).coerceAtLeast(0)
    }
}
