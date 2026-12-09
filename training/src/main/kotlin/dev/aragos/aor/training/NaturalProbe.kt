package dev.aragos.aor.training

import dev.aragos.aor.ExpansionAction
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ai.BotCandidate
import dev.aragos.aor.ai.BotObservation
import kotlin.math.abs

/** Fixed diagnostics on natural games, with at most one fork and three alternatives per deal. */
internal enum class NaturalProbe {
    PATRONAGE,
    CAPITAL,
    PLAGUE,
    OPENING;

    data class Choice(val command: String, val facts: Map<String, Any> = emptyMap())

    data class Outcome(val choice: Choice, val gain: Double)

    data class Result(
        val seed: Int,
        val configuration: String,
        val roster: String,
        val seat: Int,
        val games: Int,
        val opportunities: Int,
        val epoch: Int?,
        val capital: String?,
        val selected: Choice?,
        val alternatives: List<Outcome>,
    )

    fun collect(
        seed: Int,
        configuration: String,
        roster: String,
        focal: Int,
        play: (RolloutDecision) -> Double,
    ): Result {
        val future = seed xor 1103515245
        var opportunities = 0
        var continuation: DecisionContinuation? = null
        var choices = emptyList<Choice>()
        var chosen: Choice? = null
        var epoch: Int? = null
        var capital: String? = null
        val before =
            play(
                RolloutDecision { seat, observation, view, selected, _, _ ->
                    if (seat != focal) return@RolloutDecision null
                    val candidates = compare(observation, view, selected)
                    if (candidates.size < 2) return@RolloutDecision null
                    opportunities++
                    if (chosen != null) return@RolloutDecision null
                    chosen = candidates.first()
                    choices = candidates.drop(1).distinctBy(Choice::command).take(3)
                    epoch = view.currentEpoch
                    capital = view.players.first { it.id.value == observation.playerId }.capital
                    BranchMove(selected, future) { continuation = it }
                }
            )
        val origin = continuation
        val outcomes =
            if (origin == null) emptyList()
            else
                choices.map { choice ->
                    Outcome(choice, origin.play(choice.command, future).winShare(focal) - before)
                }
        return Result(
            seed,
            configuration,
            roster,
            focal,
            1 + outcomes.size,
            opportunities,
            epoch,
            capital,
            chosen,
            outcomes,
        )
    }

    private fun compare(
        observation: BotObservation,
        view: GameView,
        selected: String,
    ): List<Choice> {
        val actor = PlayerId(observation.playerId)
        val offered = observation.candidates.map(BotCandidate::command).toSet()
        return when (this) {
            PATRONAGE -> {
                val claims = view.patronageOffers.filter { it.cost > 0 && it.command in offered }
                if (observation.decision != "purchase-advances" || claims.isEmpty())
                    return emptyList()
                val choices = claims.map { claim ->
                    val leader =
                        view.playedLeaderDiscounts.firstOrNull {
                            it.leader.cardId == claim.command.substringAfter(' ')
                        }
                    Choice(
                        claim.command,
                        mapOf(
                            "fee" to claim.cost,
                            "payee" to claim.recipient.value,
                            "cashAfter" to claim.payerCashAfter,
                            "discounts" to
                                leader?.discounts.orEmpty().associate {
                                    it.advance.toString() to it.effectiveDiscount
                                },
                        ),
                    )
                }
                val plain =
                    observation.candidates
                        .filter { it.family == "advance" }
                        .minByOrNull(BotCandidate::cashCost)
                listOf(choices.firstOrNull { it.command == selected } ?: Choice(selected)) +
                    choices.filterNot { it.command == selected } +
                    listOfNotNull(
                        plain
                            ?.takeIf { it.command != selected }
                            ?.let {
                                Choice(it.command, mapOf("price" to it.cashCost))
                            }
                    ) +
                    listOfNotNull(Choice("pass").takeIf { "pass" in offered && selected != "pass" })
            }
            CAPITAL -> {
                if (observation.decision != "expand") return emptyList()
                val foreign =
                    view.players.filter { it.id != actor }.mapNotNull { it.capital }.toSet()
                val commodity =
                    view.catalog
                        ?.provinces
                        .orEmpty()
                        .filter { it.commodities.isNotEmpty() }
                        .map { it.id }
                        .toSet()
                val attacks =
                    view.expansionOffers
                        .filter {
                            it.primaryAction == ExpansionAction.ATTACK &&
                                it.destination.value in foreign &&
                                it.destination in commodity &&
                                "attack ${it.destination}" in offered
                        }
                        .map {
                            Choice(
                                "attack ${it.destination}",
                                mapOf(
                                    "commitment" to it.requiredTokens,
                                    "diceWinProbability" to (it.competitionWinProbability ?: 0.0),
                                ),
                            )
                        }
                if (attacks.isEmpty()) return emptyList()
                val market =
                    view.expansionOffers
                        .filter {
                            it.primaryAction == ExpansionAction.PLACE &&
                                it.establishesMarker &&
                                "place ${it.requiredTokens} ${it.destination}" in offered
                        }
                        .maxByOrNull { (it.incomeAfter ?: 0) - (it.incomeBefore ?: 0) }
                val choices =
                    attacks +
                        listOfNotNull(
                            market?.let {
                                Choice(
                                    "place ${it.requiredTokens} ${it.destination}",
                                    mapOf("commitment" to it.requiredTokens),
                                )
                            }
                        ) +
                        listOfNotNull(Choice("pass").takeIf { "pass" in offered })
                listOf(choices.firstOrNull { it.command == selected } ?: Choice(selected)) +
                    choices.filterNot { it.command == selected }
            }
            PLAGUE -> {
                if (observation.decision != "play-cards") return emptyList()
                val reference =
                    view.hand.firstOrNull { it.definition.id == "black-death" }?.reference
                        ?: return emptyList()
                val leader =
                    view.scores
                        .filter { it.player != actor }
                        .maxByOrNull {
                            it.total ?: Int.MIN_VALUE
                        }
                        ?.player
                val areas =
                    view.cardOffers
                        .firstOrNull { it.reference == reference }
                        ?.choices
                        .orEmpty()
                        .filter { it.command in offered }
                        .map { area ->
                            val own = area.boardLosses.filter { it.owner == actor }
                            val lead = area.boardLosses.filter { it.owner == leader }
                            Choice(
                                checkNotNull(area.command) { "A legal area needs a command." },
                                mapOf(
                                    "ownMarkers" to own.count { it.markerControlLost },
                                    "leaderMarkers" to lead.count { it.markerControlLost },
                                    "ownTokens" to own.sumOf { it.tokensRemoved },
                                    "leaderTokens" to lead.sumOf { it.tokensRemoved },
                                ),
                            )
                        }
                        .sortedWith(
                            compareBy<Choice> { it.facts["ownMarkers"] as Int }
                                .thenByDescending { it.facts["leaderMarkers"] as Int }
                        )
                if (areas.isEmpty()) return emptyList()
                listOf(areas.firstOrNull { it.command == selected } ?: Choice(selected)) +
                    areas.filterNot { it.command == selected }
            }
            OPENING -> {
                if (observation.decision != "buy-tokens" || view.turnNumber != 1) return emptyList()
                val quotes =
                    view.tokenPurchaseOffers.filter { "buy-tokens ${it.amount}" in offered }
                val current =
                    quotes.firstOrNull { "buy-tokens ${it.amount}" == selected }
                        ?: return emptyList()
                val sizes =
                    listOfNotNull(
                        current,
                        quotes
                            .filter { it.amount < current.amount }
                            .minByOrNull { abs(it.amount - current.amount) },
                        quotes
                            .filter { it.amount > current.amount }
                            .minByOrNull { abs(it.amount - current.amount) },
                        quotes.filter { it.amount <= 0 }.maxByOrNull { it.amount },
                    )
                sizes.distinct().map {
                    Choice(
                        "buy-tokens ${it.amount}",
                        mapOf(
                            "signedBid" to it.amount,
                            "cashPaid" to it.cost,
                            "tokensReceived" to it.tokensReceived,
                            "poolAfter" to it.poolAfter,
                        ),
                    )
                }
            }
        }
    }
}
