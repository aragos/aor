package dev.aragos.aor.ai

import dev.aragos.aor.AppliedLeaderDiscount
import dev.aragos.aor.ExpansionOfferView
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.ViolationCode

/** Projects the evaluated responses from the acting seat's authorized view. */
object QualifiedHardPolicy {
    fun genoaOpening(observation: BotObservation, view: GameView): BotObservation {
        if (observation.decision != "buy-tokens" || view.turnNumber != 1) return observation
        val own = view.players.single { it.id.value == observation.playerId }
        if (own.capital != "genoa") return observation
        val opening =
            observation.candidates.firstOrNull { it.command == "buy-tokens 24" }
                ?: return observation
        return observation.copy(candidates = listOf(opening))
    }

    fun patronage(observation: BotObservation, view: GameView): BotObservation {
        val rejected =
            view.patronageOffers
                .filter { it.cost > 0 }
                .filterNot { offer ->
                    val leader =
                        view.playedLeaderDiscounts.single {
                            "patronize ${it.leader.cardId}" == offer.command
                        }
                    val discounts = leader.discounts.associateBy { it.advance }
                    view.advanceOffers.any { advance ->
                        val reason = advance.unavailableReason
                        if (reason != null && reason != ViolationCode.INSUFFICIENT_CASH.name) {
                            return@any false
                        }
                        val quote = advance.priceBreakdown ?: return@any false
                        val credit = discounts[advance.advance] ?: return@any false
                        if (credit.conditionalAmount <= 0) return@any false
                        val after =
                            quote
                                .copy(
                                    leaders =
                                        quote.leaders +
                                            AppliedLeaderDiscount(
                                                leader.leader.cardId,
                                                credit.conditionalAmount,
                                                credit.writtenRecordBonus,
                                            )
                                )
                                .price
                        after <= offer.payerCashAfter && quote.price - after > offer.cost
                    }
                }
                .map { it.command }
                .toSet()
        if (rejected.isEmpty()) return observation
        return observation.copy(
            candidates = observation.candidates.filterNot { it.command in rejected }
        )
    }

    fun attackResponses(observation: BotObservation, view: GameView): Map<String, String> {
        val attacks = observation.candidates.filter { it.command.startsWith("attack ") }
        if (attacks.isEmpty()) return emptyMap()
        val actor = PlayerId(observation.playerId)
        val scores =
            view.scores
                .mapNotNull { row ->
                    row.total?.takeIf { row.player != actor }?.let { row.player to it }
                }
                .toMap()
        val advances =
            view.players.filter { it.id in scores }.associate { it.id to it.advances.size }
        val threats = advances.mapValues { (id, count) ->
            val score = checkNotNull(scores[id]) { "Threat score requires an active rival." }
            2 * advances.values.count { it < count } + scores.values.count { it < score }
        }
        val strongest = threats.values.maxOrNull() ?: return emptyMap()
        val leaders = threats.filterValues { it == strongest }.keys
        val targets =
            view.board
                .filter { province ->
                    province.marker?.owner in leaders || province.tokens.any { it.owner in leaders }
                }
                .map { it.id }
                .toSet()
        val offers = view.expansionOffers.associateBy(ExpansionOfferView::destination)
        val attacksWithOdds = attacks.mapNotNull { candidate ->
            val destination = ProvinceId(candidate.command.removePrefix("attack "))
            val odds = offers[destination]?.competitionWinProbability ?: return@mapNotNull null
            Attack(candidate, destination, odds)
        }
        val rankedTargets =
            attacksWithOdds
                .filter { it.destination in targets }
                .sortedWith(
                    compareBy<Attack> { it.candidate.tokenCost }
                        .thenByDescending { it.odds }
                        .thenByDescending { metric(it.candidate, "commodity") }
                        .thenBy { it.candidate.command }
                )
        return attacksWithOdds
            .filterNot { it.destination in targets }
            .mapNotNull { base ->
                val replacement = rankedTargets.firstOrNull { target ->
                    target.candidate.tokenCost <= base.candidate.tokenCost + 1 &&
                        target.odds >= base.odds - .10 &&
                        metric(target.candidate, "commodity") >=
                            .9 * metric(base.candidate, "commodity") &&
                        metric(target.candidate, "reach") >= .9 * metric(base.candidate, "reach")
                }
                replacement?.let { base.candidate.command to it.candidate.command }
            }
            .toMap()
    }

    private data class Attack(
        val candidate: BotCandidate,
        val destination: ProvinceId,
        val odds: Double,
    )

    private fun metric(candidate: BotCandidate, key: String): Double =
        candidate.features[key] ?: 0.0
}
