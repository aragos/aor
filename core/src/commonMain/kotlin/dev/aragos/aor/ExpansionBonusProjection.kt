package dev.aragos.aor

/** Current public eligible white markers, in actual turn order; no future bonus is promised. */
data class ExpansionBonusPlayerView(val player: PlayerId, val eligibleMarkers: Int)

/**
 * Public research projection. [leader] is who would earn the bonus at this board position, not a
 * prediction of later expansion. It is absent when no active player has an eligible marker.
 * Placement origins distinguish ordinary expansion, event rebuilding and voluntary rebuilding.
 */
data class ExpansionBonusView(
    val players: List<ExpansionBonusPlayerView>,
    /** Public currently eligible market markers, by province and owner. */
    val eligibleMarkers: Map<ProvinceId, PlayerId> = emptyMap(),
    /** Peaceful placements that would rebuild a marker without earning bonus credit. */
    val excludedRebuilds: Set<ProvinceId> = emptySet(),
) {
    val leader: PlayerId?
        get() =
            players.maxByOrNull { it.eligibleMarkers }?.takeIf { it.eligibleMarkers > 0 }?.player
}

/** Public research quote using the same eligibility as the actual expansion bonus. */
object ExpansionBonusProjection {
    fun from(state: GameState): ExpansionBonusView {
        val active = state.turnOrder.filter { state.playerState(it).misery != MiseryStep.CHAOS }
        val eligible = buildMap {
            for ((province, pieces) in state.board.pieces) {
                if (pieces !is ProvincePieces.Marker || pieces.owner !in active) continue
                if (pieces.side != PieceSide.WHITE) continue
                val origin = state.flow.markerOrigins[province] ?: MarkerPlacementOrigin.EXPANSION
                if (state.rebuiltMarkerBonus.counts(origin)) put(province, pieces.owner)
            }
        }
        val counts = eligible.values.groupingBy { it }.eachCount()
        val excluded =
            (state.flow.voluntaryReduced + state.flow.eventReduced).filterNot { province ->
                state.rebuiltMarkerBonus.counts(
                    state.markerPlacementOrigin(province, newAcquisition = false)
                )
            }
        return ExpansionBonusView(
            players = active.map { ExpansionBonusPlayerView(it, counts[it] ?: 0) },
            eligibleMarkers = eligible,
            excludedRebuilds = excluded.toSet(),
        )
    }
}
