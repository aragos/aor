package dev.aragos.aor

internal data class PlayerHistory(
    val state: GameState,
    val lines: List<String>,
    val events: List<HistoryEventView>,
    val statistics: List<GameStatisticsPoint>,
)

/** History follows the same private audiences as live hands, including both sides of a trade. */
internal object HistoryProjection {
    /** Projects private history and the final state in the same replay of every revision delta. */
    fun forPlayer(stored: StoredGame, viewer: PlayerId?): PlayerHistory {
        var state = GameState(stored.header)
        var tokenBatch: TokenPurchaseBatch? = null
        val events = mutableListOf<HistoryEventView>()
        val statistics = mutableListOf<GameStatisticsPoint>()
        val lines = buildList {
            for (recorded in stored.effectiveEntries()) {
                val entry = TextCodec.parse(recorded.text)
                add(line(state, entry, viewer))
                val transition = state.transition(entry)
                val after = transition.state
                val purchase = (entry as? Entry.Action)?.command as? Command.BuyTokens
                if (entry is Entry.Action && purchase != null) {
                    val previous =
                        tokenBatch?.takeIf { batch ->
                            batch.before.turnNumber == state.turnNumber
                        } ?: TokenPurchaseBatch(recorded.id, state)
                    val batch =
                        previous.copy(amounts = previous.amounts + (entry.actor to purchase.amount))
                    if (batch.revealed(after)) {
                        val paid = transition.applied
                        events.add(
                            HistoryEvents.tokenPurchases(
                                batch.firstEntryId,
                                batch.before,
                                paid,
                                batch.amounts,
                            )
                        )
                        tokenBatch = null
                    } else {
                        tokenBatch = batch
                    }
                    events.addAll(
                        HistoryEvents.projectAll(
                                recorded.id,
                                state,
                                after,
                                entry,
                                viewer,
                                transition,
                            )
                            .filterNot { event -> event.kind == HistoryEventKind.BUY_TOKENS }
                    )
                } else {
                    tokenBatch = null
                    events.addAll(
                        HistoryEvents.projectAll(
                            recorded.id,
                            state,
                            after,
                            entry,
                            viewer,
                            transition,
                        )
                    )
                }
                if (after.turnNumber != null && after.turnNumber != state.turnNumber) {
                    statistics.add(GameStatisticsPoint.from(after))
                }
                state = after
            }
            stored.revisions
                .filter {
                    it.replaceFrom != null ||
                        it.storageArchive != null ||
                        it.adminAuthor != null ||
                        (it.id > 1 && it.undoPolicy != null) ||
                        it.abandonment != null
                }
                .forEach { revision ->
                    add(
                        "# revision ${revision.id} by ${revision.adminAuthor?.let { if (viewer == null) "administrator" else "admin:$it" } ?: revision.author}: ${revision.command}"
                    )
                }
        }
        if (state.stage == Stage.FINISHED) {
            statistics.add(GameStatisticsPoint.from(state))
        }
        events.addAll(stored.auditEvents())
        return PlayerHistory(
            state,
            lines,
            events.sortedBy { it.id.substringBefore(':').toIntOrNull() ?: 0 },
            statistics.toList(),
        )
    }

    /** [startEntry] is the number of effective entries before the completed activity. */
    fun hasAutomatedDecision(
        game: StoredGame,
        startEntry: Int,
        players: Set<PlayerId>,
        excludeOrderSwaps: Boolean = false,
    ): Boolean {
        val entries = game.effectiveEntries().drop(startEntry)
        val decisions = entries.mapNotNull { recorded ->
            val action = TextCodec.parse(recorded.text) as? Entry.Action
            val command = action?.command
            recorded.id.takeIf {
                action?.actor in players &&
                    command != TurnCommand.Pass &&
                    command != TurnCommand.BuyCard &&
                    (!excludeOrderSwaps || command !is TurnCommand.SwapOrder)
            }
        }
        if (decisions.isEmpty()) return false
        val ids = decisions.toSet()
        return forPlayer(game, viewer = null).events.any { event ->
            (event.actor != null && event.id in ids) ||
                (event.id == "${entries.first().id}:token_purchases" &&
                    event.tokenPurchases.any { it.player in players })
        }
    }

    /** Public audit facts are shared by viewers; prefixes are bounded and local to this replay. */
    internal fun auditEvents(stored: StoredGame): List<HistoryEventView> {
        val events = mutableListOf<HistoryEventView>()
        val revisionEntries = mutableListOf<String>()
        val prefixes = ReplayPrefixes(stored.header, stored.revisions)
        var revisionState = GameState(stored.header)
        stored.revisions.forEach { revision ->
            val before = revisionState
            val consent = revision.abandonment
            val rewind = revision.replaceFrom != null && revision.command.startsWith("undo ")
            if (consent != null || rewind || revision.abandonmentCheckpoint != null) {
                val participants =
                    stored.header.players.map { player ->
                        HistoryParticipantView(
                            player.id,
                            player.name,
                            before.players[player.id]?.capital,
                        )
                    }
                val kind =
                    if (consent != null)
                        HistoryEventKind.valueOf("ABANDONMENT_${consent.operation}")
                    else if (rewind) HistoryEventKind.REWIND else HistoryEventKind.ABANDONMENT_CLOSE
                events.add(
                    HistoryEventView(
                        id = "${revision.id}:audit",
                        kind = kind,
                        actor =
                            revision.author.takeIf {
                                revision.adminAuthor == null &&
                                    revision.command != ABANDON_FOR_CHAOS
                            },
                        turnNumber = before.turnNumber,
                        stage = before.stage,
                        detail =
                            consent?.closure?.name
                                ?: AbandonmentClosure.UPGRADED.name.takeIf {
                                    revision.abandonmentCheckpoint != null
                                },
                        participants = participants,
                    )
                )
            }
            val prefix =
                revision.replaceFrom?.let {
                    val prefix = prefixes.restore(revisionEntries, it)
                    revisionEntries.subList(it, revisionEntries.size).clear()
                    prefix
                } ?: revisionState
            revisionState =
                revision.entries.fold(prefix) { current, text ->
                    prefixes.step(current, TextCodec.parse(text))
                }
            revisionEntries.addAll(revision.entries)
        }
        return events.toList()
    }

    /**
     * Hold the batch until reveal, so an appended log never rewrites an already published event.
     */
    private data class TokenPurchaseBatch(
        val firstEntryId: String,
        val before: GameState,
        val amounts: Map<PlayerId, Int> = emptyMap(),
    ) {
        fun revealed(after: GameState): Boolean {
            val active =
                before.playerIds.filter { player ->
                    before.playerState(player).misery != MiseryStep.CHAOS
                }
            return amounts.keys == active.toSet() &&
                active.all { player ->
                    after.playerState(player).tokenPurchase != null
                }
        }
    }

    fun line(before: GameState, entry: Entry, viewer: PlayerId?): String =
        when (entry) {
            is Entry.Shuffle -> "!shuffle <hidden>"
            is GameOutcome.Draw ->
                if (entry.player == viewer) {
                    entry.toText()
                } else {
                    "!draw ${entry.player} ${entry.reference} <hidden>"
                }
            is GameOutcome.Trade ->
                if (viewer == entry.owner || viewer == entry.recipient) {
                    entry.toText()
                } else {
                    "!trade ${entry.owner} ${entry.recipient} <hidden>"
                }
            is Entry.Action -> action(before, entry, viewer)
            else -> entry.toText()
        }

    private fun action(before: GameState, entry: Entry.Action, viewer: PlayerId?): String {
        val command = entry.command
        return when {
            entry.actor != viewer && command is Command.ReturnCard ->
                "${entry.actor}: return-card <hidden>"
            command is BoardCommand.OfferCard && viewer !in BoardGame.tradeParticipants(before) ->
                "${entry.actor}: offer-card <hidden>"
            command is CardCommand.PlayCard || command is TurnCommand.DiscardCard -> {
                val reference =
                    when (command) {
                        is CardCommand.PlayCard -> command.reference
                        is TurnCommand.DiscardCard -> command.reference
                        else -> error("A public card action requires a card reference.")
                    }
                val card =
                    before.playerState(entry.actor).hand.singleOrNull { card ->
                        card.reference == reference
                    }
                if (card == null) entry.toText() else "${entry.toText()} [${card.definition.id}]"
            }
            else -> entry.toText()
        }
    }
}
