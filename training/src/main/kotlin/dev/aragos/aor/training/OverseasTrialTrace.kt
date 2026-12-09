package dev.aragos.aor.training

import dev.aragos.aor.GameState
import dev.aragos.aor.PlayerId
import dev.aragos.aor.ProvincePieces

/** Overseas markers observed at the start of each sampled turn. */
internal class OverseasTrialTrace {
    data class Summary(
        val ownPeak: Int,
        val rivalPeak: Int,
        val firstRivalClusterTurn: Int?,
    )

    private var ownPeak = 0
    private var rivalPeak = 0
    private var firstRivalClusterTurn: Int? = null

    fun observe(state: GameState, actor: PlayerId, rival: PlayerId) {
        val overseasMarkers =
            state.board.pieces.mapNotNull { (province, pieces) ->
                val marker = pieces as? ProvincePieces.Marker ?: return@mapNotNull null
                val region = state.catalog.map.province(province).overseas ?: return@mapNotNull null
                marker.owner to region
            }
        ownPeak = maxOf(ownPeak, overseasMarkers.count { (owner, _) -> owner == actor })
        val rivalHeld = overseasMarkers.filter { (owner, _) -> owner == rival }
        rivalPeak = maxOf(rivalPeak, rivalHeld.size)
        if (
            firstRivalClusterTurn == null &&
                rivalHeld.groupingBy { (_, region) -> region }.eachCount().values.any { it >= 2 }
        ) {
            firstRivalClusterTurn = state.turnNumber
        }
    }

    fun summary(): Summary = Summary(ownPeak, rivalPeak, firstRivalClusterTurn)
}
