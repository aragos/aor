package dev.aragos.aor.training

import dev.aragos.aor.GameView
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvinceDefinition

/** Public overseas markets held by an active rival with two or more markets in that region. */
internal fun GameView.overseasConcentration(
    actor: PlayerId
): Map<PlayerId, List<ProvinceDefinition>> {
    val rivals =
        players.filter { it.id != actor && it.misery != MiseryStep.CHAOS }.map { it.id }.toSet()
    val markets = board.mapNotNull { province ->
        val owner = province.marker?.owner ?: return@mapNotNull null
        if (owner !in rivals) return@mapNotNull null
        val definition = catalog?.province(province.id) ?: return@mapNotNull null
        if (definition.overseas == null) return@mapNotNull null
        owner to definition
    }
    return markets
        .groupBy { (owner, province) -> owner to province.overseas }
        .values
        .filter { it.size >= 2 }
        .flatten()
        .groupBy({ (owner, _) -> owner }) { (_, province) ->
            province
        }
}
