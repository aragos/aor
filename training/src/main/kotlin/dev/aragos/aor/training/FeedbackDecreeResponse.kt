package dev.aragos.aor.training

import dev.aragos.aor.AdvanceCategory
import dev.aragos.aor.AdvanceDefinition
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.AdvancePurchases
import dev.aragos.aor.GameView
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PlayerView
import dev.aragos.aor.ai.BotObservation

/** Re-rank authorized Decree categories by public, near-term purchase opportunity. */
internal object FeedbackDecreeResponse {
    private val categories =
        setOf(AdvanceCategory.SCIENCE, AdvanceCategory.RELIGION, AdvanceCategory.EXPLORATION)

    fun choose(observation: BotObservation, view: GameView, ordinary: String): String {
        if (!ordinary.startsWith("play ")) return ordinary
        val reference = ordinary.split(' ').getOrNull(1) ?: return ordinary
        if (view.hand.none { it.reference == reference && it.definition.id == "papal-decree" })
            return ordinary
        val actor = PlayerId(observation.playerId)
        val others = view.scores.filter { it.player != actor && it.total != null }
        val highScore = others.mapNotNull { it.total }.maxOrNull() ?: return ordinary
        val leaders = others.filter { it.total == highScore }.map { it.player }.toSet()
        val own = view.players.single { it.id == actor }
        val advances = view.catalog?.advances ?: return ordinary
        val opponents = view.players.filter { it.id in leaders }
        val choices =
            observation.candidates.mapNotNull { candidate ->
                val prefix = "play $reference category "
                if (!candidate.command.startsWith(prefix)) return@mapNotNull null
                val text = candidate.command.removePrefix(prefix)
                val category = categories.firstOrNull { it.name.equals(text, ignoreCase = true) }
                val value =
                    if (category == null) 0.0
                    else
                        opponents.map { loss(it, advances, category) }.average() -
                            loss(own, advances, category)
                candidate.command to value
            }
        return choices
            .maxWithOrNull(
                compareBy<Pair<String, Double>> { it.second }.thenBy { it.first == ordinary }
            )
            ?.first ?: ordinary
    }

    private fun loss(
        player: PlayerView,
        catalog: List<AdvanceDefinition>,
        barred: AdvanceCategory,
    ): Double {
        val options =
            catalog
                .filter {
                    it.id !in player.advances && player.advances.containsAll(it.prerequisites)
                }
                .mapNotNull { advance ->
                    val ownedCredit =
                        catalog
                            .filter { it.category == advance.category && it.id in player.advances }
                            .sumOf(AdvanceDefinition::credit)
                    val research =
                        AdvancePurchases.institutionalResearchCredit(
                            advance.id,
                            AdvanceId.INSTITUTIONAL_RESEARCH in player.advances,
                        )
                    val price = (advance.cost - ownedCredit - research).coerceAtLeast(0)
                    if (price > player.cash) null
                    else advance.category to (.25 * advance.cost + advance.cost - price)
                }
        val current = options.maxOfOrNull { it.second } ?: 0.0
        val remaining = options.filter { it.first != barred }.maxOfOrNull { it.second } ?: 0.0
        return current - remaining
    }
}
