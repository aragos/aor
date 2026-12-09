package dev.aragos.aor.training

import dev.aragos.aor.ExpansionOfferView
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.ai.BotCandidate
import dev.aragos.aor.ai.BotObservation

/** Experimental tie-breaks for attacks with comparable cost, battle odds, and commodity value. */
internal enum class FeedbackAttackResponse(
    private val tokenIncrease: Int = 1,
    private val chanceDrop: Double = .10,
    private val retainedFraction: Double = .9,
) {
    SCORE,
    ADVANCE_COUNT,
    SCORE_PRESERVE(tokenIncrease = 0, chanceDrop = 0.0, retainedFraction = 1.0),
    ADVANCE_COUNT_PRESERVE(tokenIncrease = 0, chanceDrop = 0.0, retainedFraction = 1.0),
    COMBINED_THREAT,
    COMBINED_THREAT_PRESERVE(tokenIncrease = 0, chanceDrop = 0.0, retainedFraction = 1.0);

    fun choose(observation: BotObservation, view: GameView, ordinary: String): String {
        if (!ordinary.startsWith("attack ")) return ordinary
        val actor = PlayerId(observation.playerId)
        val scores =
            view.scores
                .mapNotNull { row ->
                    row.total?.takeIf { row.player != actor }?.let { row.player to it }
                }
                .toMap()
        val advances =
            view.players
                .filter { it.id in scores }
                .associate { rival -> rival.id to rival.advances.size }
        val threats =
            when (this) {
                SCORE,
                SCORE_PRESERVE -> scores
                ADVANCE_COUNT,
                ADVANCE_COUNT_PRESERVE -> advances
                COMBINED_THREAT,
                COMBINED_THREAT_PRESERVE ->
                    advances.mapValues { (id, count) ->
                        val score =
                            checkNotNull(scores[id]) { "Threat score requires an active rival." }
                        // Ordinal ranks give advances twice the weight of score and share ties.
                        2 * advances.values.count { it < count } +
                            scores.values.count { it < score }
                    }
            }
        val strongest = threats.values.maxOrNull() ?: return ordinary
        val leaders = threats.filterValues { it == strongest }.keys
        val current = ProvinceId(ordinary.removePrefix("attack "))
        val targets =
            view.board
                .filter { province ->
                    province.marker?.owner in leaders || province.tokens.any { it.owner in leaders }
                }
                .map { it.id }
                .toSet()
        if (current in targets) return ordinary
        val baseline = observation.candidates.single { it.command == ordinary }
        val offers = view.expansionOffers.associateBy(ExpansionOfferView::destination)
        val baseChance = offers[current]?.competitionWinProbability ?: return ordinary
        val candidates =
            observation.candidates.filter { candidate ->
                if (!candidate.command.startsWith("attack ")) return@filter false
                val destination = ProvinceId(candidate.command.removePrefix("attack "))
                val odds = offers[destination]?.competitionWinProbability ?: return@filter false
                destination in targets &&
                    candidate.tokenCost <= baseline.tokenCost + tokenIncrease &&
                    odds >= baseChance - chanceDrop &&
                    metric(candidate, "commodity") >=
                        retainedFraction * metric(baseline, "commodity") &&
                    metric(candidate, "reach") >= retainedFraction * metric(baseline, "reach")
            }
        return candidates
            .minWithOrNull(
                compareBy<BotCandidate> { it.tokenCost }
                    .thenByDescending {
                        offers[ProvinceId(it.command.removePrefix("attack "))]
                            ?.competitionWinProbability
                    }
                    .thenByDescending { metric(it, "commodity") }
                    .thenBy(BotCandidate::command)
            )
            ?.command ?: ordinary
    }

    private fun metric(candidate: BotCandidate, key: String): Double =
        candidate.features[key] ?: 0.0
}
