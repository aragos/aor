package dev.aragos.aor

/** Creator-run policy input for one seat. Card candidates are private to the selected seat. */
data class BotAgreementSeat(
    val seat: PlayerId,
    val table: AgreementsView,
    val scores: Map<PlayerId, Int>,
    val cards: List<AgreementCardProspect>,
    val played: List<BotPlayedCard>,
    /** True only during this seat's ordinary, uninterrupted play-cards decision. */
    val playing: Boolean,
) {
    companion object {
        internal fun from(
            game: StoredGame,
            choices: Map<PlayerId, String>,
        ): List<BotAgreementSeat> {
            val state = game.state()
            if (state.stage != Stage.PLAY_CARDS) return emptyList()
            val scores =
                ScoreView.from(state)
                    .mapNotNull { score ->
                        score.total?.let { score.player to it }
                    }
                    .toMap()
            val history by lazy {
                HistoryProjection.forPlayer(game, viewer = null).events.filter { event ->
                    event.stage == Stage.PLAY_CARDS &&
                        event.turnNumber == state.turnNumber &&
                        event.kind == HistoryEventKind.PLAY_CARD
                }
            }
            return game.bots.keys.mapNotNull { seat ->
                val view = Agreements.view(game, seat)
                val currentOffers = view.offers.filter { it.windowId == view.windowId }
                if (
                    seat !in view.remainingPlayers &&
                        currentOffers.none { it.operations.isNotEmpty() }
                ) {
                    return@mapNotNull null
                }
                val playing = choices[seat] == "play-cards"
                val plays =
                    if (playing && currentOffers.any { seat in it.signatories }) {
                        history.filter { it.actor == seat }.map(BotPlayedCard::from)
                    } else emptyList()
                BotAgreementSeat(
                    seat = seat,
                    table = view.copy(offers = currentOffers),
                    scores = scores,
                    cards =
                        if (seat in view.remainingPlayers) {
                            CardGame.agreementProspects(state, seat)
                        } else {
                            emptyList()
                        },
                    played = plays,
                    playing = playing,
                )
            }
        }
    }
}

/** Public facts of one ordinary card play, available to the policy after a host restart. */
data class BotPlayedCard(
    val revision: Int,
    val payouts: Map<PlayerId, Int>,
    val target: PlayerId?,
) {
    companion object {
        internal fun from(event: HistoryEventView): BotPlayedCard =
            BotPlayedCard(
                revision = event.id.substringBefore(':').toInt(),
                payouts =
                    if (event.commodity == null) emptyMap()
                    else event.cashChanges.associate { it.player to it.amount },
                target = event.target,
            )
    }
}
