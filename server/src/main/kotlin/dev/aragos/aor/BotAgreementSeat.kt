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
            val window = Agreements.window(game) ?: return emptyList()
            val metadata =
                game.agreements.copy(
                    offers = game.agreements.offers.filter { it.windowId == window.id }
                )
            val scores = scores(state)
            val history by lazy {
                HistoryProjection.forPlayer(game, viewer = null).events.filter { event ->
                    event.stage == Stage.PLAY_CARDS &&
                        event.turnNumber == state.turnNumber &&
                        event.kind == HistoryEventKind.PLAY_CARD
                }
            }
            return game.bots.keys.mapNotNull { seat ->
                current(
                    seat,
                    Agreements.view(metadata, seat, window, game.revision),
                    choices[seat] == "play-cards",
                    scores,
                    { CardGame.agreementProspects(state, seat) },
                    { history.filter { it.actor == seat }.map(::playedCard) },
                )
            }
        }

        internal fun scores(state: GameState): Map<PlayerId, Int> =
            ScoreView.from(state)
                .mapNotNull { score -> score.total?.let { score.player to it } }
                .toMap()

        /**
         * [table] contains only proposals for the current window. Read only this seat's private
         * cards.
         */
        internal fun current(
            seat: PlayerId,
            table: AgreementsView,
            playing: Boolean,
            scores: Map<PlayerId, Int>,
            cards: () -> List<AgreementCardProspect>,
            played: () -> List<BotPlayedCard>,
        ): BotAgreementSeat? {
            val remaining = seat in table.remainingPlayers
            if (!remaining && table.offers.none { it.operations.isNotEmpty() }) return null
            return BotAgreementSeat(
                seat = seat,
                table = table,
                scores = scores,
                cards = if (remaining) cards() else emptyList(),
                played =
                    if (playing && table.offers.any { seat in it.signatories }) played()
                    else emptyList(),
                playing = playing,
            )
        }
    }
}

internal fun playedCard(event: HistoryEventView): BotPlayedCard =
    BotPlayedCard(
        revision = event.id.substringBefore(':').toInt(),
        payouts =
            if (event.commodity == null) emptyMap()
            else event.cashChanges.associate { it.player to it.amount },
        target = event.target,
    )
