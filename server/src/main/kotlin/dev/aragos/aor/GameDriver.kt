package dev.aragos.aor

import java.security.SecureRandom

/** A committed transaction's entries are a delta, not a complete history snapshot. */
data class Revision(
    val id: Int,
    val parent: Int?,
    val author: PlayerId,
    val command: String,
    val entries: List<String>,
    /** Edits retain this many effective entries, then append [entries] as a replacement suffix. */
    val replaceFrom: Int? = null,
    val abandonment: AbandonmentEvent? = null,
    /** Pending request closed by this archived administrative checkpoint. */
    val abandonmentCheckpoint: java.util.UUID? = null,
    /** Present on creation and explicit setup policy commands; later revisions inherit it. */
    val undoPolicy: UndoPolicy? = null,
    /** A new engine checkpoint is authorized by this administrator and archived separately. */
    val adminAuthor: String? = null,
    val administrativeAction: AdministrativeAction? = null,
    /** Administrative audit time, in Unix milliseconds; ordinary engine deltas use zero. */
    val at: Long = 0,
    /**
     * Historical format-upgrade archive; retained for replay and audit, never added to new games.
     */
    val storageArchive: String? = null,
    /** A review pause holds the next phase's unresolved authority outcomes at this boundary. */
    val defersPhaseOutcomes: Boolean = false,
)

data class StoredGame(
    val fileVersion: Int = 7,
    val id: String,
    val header: GameHeader,
    val credentials: Map<PlayerId, String>,
    val revisions: List<Revision>,
    val name: GameName = GameName.DEFAULT,
    /** Unrevealed amounts for the current capital-bid or token-purchase batch. */
    val pendingBids: Map<PlayerId, Int> = emptyMap(),
    /** Opaque per-seat receipts; changed by each successful private write, including withdrawal. */
    val submissionVersions: Map<PlayerId, String> = emptyMap(),
    /** Recent acknowledged private-write IDs per owner; no amounts or other seats are exposed. */
    val submissionReceipts: Map<PlayerId, List<String>> = emptyMap(),
    val plans: Map<PlayerId, SavedActivityPlan> = emptyMap(),
    val planVersions: Map<PlayerId, String> = emptyMap(),
    val planReceipts: Map<PlayerId, List<String>> = emptyMap(),
    val planExecutions: Map<PlayerId, List<PlanExecution>> = emptyMap(),
    /**
     * Public table negotiations and per-seat response preferences, independent of engine replay.
     */
    val agreements: AgreementState = AgreementState(),
    /** Managed account UID per seat. Registered games have no transferable seat credentials. */
    val memberships: Map<PlayerId, String> = emptyMap(),
    /** Creation time in milliseconds since the Unix epoch. */
    val createdAt: Long = System.currentTimeMillis(),
    val initialStatus: GameStatus = GameStatus.ACTIVE,
    /** Revisions before this checkpoint are retained in [previousArchive]. */
    val baseRevision: Int = 0,
    val previousArchive: String? = null,
    /** Automated controllers keep ordinary engine seats; absent fields preserve existing saves. */
    val bots: Map<PlayerId, AutomatedPlayer> = emptyMap(),
    /** Durable browser ownership, fencing and reconciliation; never part of engine replay. */
    val botRunner: BotRunnerState? = null,
    /** Current private notes survive history changes independently of game revisions. */
    val notes: Map<PlayerId, PlayerNotes> = emptyMap(),
    val playtest: Playtest? = null,
) {
    val status: GameStatus
        get() {
            val closure = revisions.lastOrNull {
                it.command == ABANDON_FOR_CHAOS ||
                    it.abandonment?.closure == AbandonmentClosure.UNANIMOUS ||
                    it.administrativeAction == AdministrativeAction.CANCEL ||
                    it.administrativeAction == AdministrativeAction.ABANDON
            }
            return when {
                closure == null -> initialStatus
                closure.administrativeAction == AdministrativeAction.CANCEL -> GameStatus.CANCELLED
                else -> GameStatus.ABANDONED
            }
        }

    val revision: Int
        get() = revisions.last().id

    /** Consent and administrative metadata revisions do not consume a held phase. */
    internal val phaseOutcomesDeferred: Boolean
        get() =
            revisions
                .lastOrNull { it.entries.isNotEmpty() || it.replaceFrom != null }
                ?.defersPhaseOutcomes == true

    val undoPolicy: UndoPolicy
        get() =
            checkNotNull(revisions.lastOrNull { it.undoPolicy != null }?.undoPolicy) {
                "Every game must record its undo policy at creation."
            }

    /**
     * Effective public history at [revision], excluding live private submissions, plans and notes.
     */
    internal fun atRevision(revision: Int): StoredGame {
        if (revision !in (baseRevision + 1)..this.revision) {
            throw ServiceFailure(404, "REVISION_NOT_FOUND")
        }
        return copy(
            revisions = revisions.take(revision - baseRevision),
            pendingBids = emptyMap(),
            submissionVersions = emptyMap(),
            submissionReceipts = emptyMap(),
            plans = emptyMap(),
            planVersions = emptyMap(),
            planReceipts = emptyMap(),
            planExecutions = emptyMap(),
            notes = emptyMap(),
        )
    }

    /** Ordinary revisions append deltas; edits replace only their declared effective suffix. */
    fun effectiveEntries(): List<RecordedEntry> = buildList {
        for (revision in revisions) {
            val retain = revision.replaceFrom
            if (retain != null && retain < size) {
                subList(retain, size).clear()
            }
            revision.entries.forEachIndexed { index, text ->
                add(RecordedEntry("${revision.id}:$index", text))
            }
        }
    }

    @Volatile private var cachedState: GameState? = null

    /** Document validation has already replayed this exact immutable revision history. */
    internal fun rememberValidatedState(state: GameState) {
        cachedState = state
    }

    private val cachedAuditEvents: List<HistoryEventView> by lazy {
        HistoryProjection.auditEvents(this)
    }

    /** Entry-time public audit facts belong to this exact immutable revision history. */
    internal fun auditEvents(): List<HistoryEventView> = cachedAuditEvents

    /** Another seat's opening return leaves this player's dealt hand and private bid intact. */
    internal fun hasOnlyOtherOpeningReturnsSince(revision: Int, player: PlayerId): Boolean {
        if (!header.parallelOpeningReturns) return false
        val reviewed = revisions.indexOfLast { it.id == revision }
        return reviewed >= 0 &&
            revisions.subList(reviewed + 1, revisions.size).all { change ->
                change.author != player &&
                    change.replaceFrom == null &&
                    change.command.startsWith("return-card ")
            }
    }

    internal fun readyPrompts(state: GameState): List<Prompt.PlayerDecision> =
        state.playerPrompts().map { prompt ->
            if (prompt is Prompt.MultiPlayer && prompt.batchesActions) {
                prompt.copy(players = prompt.players.filterNot(pendingBids::containsKey))
            } else prompt
        }

    fun state(): GameState =
        cachedState
            ?: synchronized(this) {
                cachedState
                    ?: replay(header, effectiveEntries().map(RecordedEntry::text)).also {
                        cachedState = it
                    }
            }
}

/** Stable identity `revision:index` and canonical engine text in the effective log. */
data class RecordedEntry(val id: String, val text: String)

interface SetupRandom {
    fun shuffle(cards: List<String>): List<String>

    /** Independent unmodified dice, in the request's documented order. */
    fun roll(count: Int): List<DieRoll>
}

class AuthorityRandom : SetupRandom {
    private val random = SecureRandom()

    override fun shuffle(cards: List<String>): List<String> =
        cards.toMutableList().also { shuffled -> shuffled.shuffle(random) }.toList()

    override fun roll(count: Int): List<DieRoll> {
        require(count in 1..6) { "An authority roll requires one through six dice." }
        return List(count) { DieRoll(random.nextInt(6) + 1) }
    }
}

/** Advances the engine and batches private decisions independently of transport and storage. */
class GameDriver(private val random: SetupRandom = AuthorityRandom()) {
    /** Resolve selected variants and opening setup outcomes before publishing the new game. */
    fun create(
        id: String,
        header: GameHeader,
        credentials: Map<PlayerId, String>,
        rules: RuleOptions = RuleOptions(),
        undoPolicy: UndoPolicy = UndoPolicy.REGULAR_TURN,
    ): StoredGame {
        val entries = initialConfiguration(header.creatorId, rules)
        val entry = entries.first()
        entries.fold(GameState(header)) { state, action -> state.step(action) }
        val configured =
            StoredGame(
                id = id,
                header = header,
                credentials = credentials,
                revisions =
                    listOf(
                        Revision(
                            id = 1,
                            parent = null,
                            author = entry.actor,
                            command = entry.command.toText(),
                            entries = entries.map(TextCodec::print),
                            undoPolicy = undoPolicy,
                        )
                    ),
            )
        return submit(configured, header.creatorId, Command.Start)
    }

    fun submit(stored: StoredGame, player: PlayerId, command: Command): StoredGame {
        val ready = BotAutomation.beforeHumanAction(stored, player)
        return submit(ready, stored.state(), player, command)
    }

    /** Resolve live shorthand after authentication, then record only canonical commands. */
    fun submit(stored: StoredGame, player: PlayerId, text: String): StoredGame {
        val state = stored.state()
        val action = TextCodec.parseAction(text, state, actor = player)
        return submit(stored, player, action.command)
    }

    /**
     * Withdraw only the caller's unrevealed amount. Private changes do not advance the committed
     * revision or enter replay history; the service serializes this with reveal and checks
     * revision.
     */
    fun withdrawBid(stored: StoredGame, player: PlayerId): StoredGame {
        if (player !in stored.pendingBids) throw ServiceFailure(422, "NO_PENDING_BID")
        return stored.copy(pendingBids = stored.pendingBids - player)
    }

    private fun submit(
        stored: StoredGame,
        state: GameState,
        player: PlayerId,
        command: Command,
    ): StoredGame {
        return when (command) {
            is Command.BidCapital ->
                submitSealedDecision(
                    state = state,
                    player = player,
                    value = command.amount,
                    pendingValues = stored.pendingBids,
                    revealCommand = "reveal-capital-bids",
                    createCommand = Command::BidCapital,
                    withPending = { pending -> stored.copy(pendingBids = pending) },
                )
            is Command.BuyTokens ->
                submitSealedDecision(
                    state = state,
                    player = player,
                    value = command.amount,
                    pendingValues = stored.pendingBids,
                    revealCommand = "reveal-token-purchases",
                    createCommand = Command::BuyTokens,
                    withPending = { pending -> stored.copy(pendingBids = pending) },
                )
            else ->
                commit(
                    stored = stored,
                    state = state,
                    player = player,
                    command = command.toText(),
                    actions = listOf(Entry.Action(actor = player, command = command)),
                )
        }
    }

    private fun <T> submitSealedDecision(
        state: GameState,
        player: PlayerId,
        value: T,
        pendingValues: Map<PlayerId, T>,
        revealCommand: String,
        createCommand: (T) -> Command,
        withPending: (Map<PlayerId, T>) -> StoredGame,
    ): StoredGame {
        state.step(Entry.Action(actor = player, command = createCommand(value)))
        val pending = pendingValues + (player to value)
        val required =
            state.sealedPrompt()?.players
                ?: error("Private submissions require a simultaneous player prompt.")
        if (state.stage == Stage.SETUP_RETURN || required.any { it !in pending }) {
            return withPending(pending)
        }
        return commit(
            stored = withPending(emptyMap()),
            state = state,
            player = player,
            command = revealCommand,
            actions =
                state.playerIds.filter(required::contains).map { participant ->
                    Entry.Action(
                        actor = participant,
                        command =
                            createCommand(
                                requireNotNull(pending[participant]) {
                                    "Every participant must have submitted a private decision: $participant."
                                }
                            ),
                    )
                },
        )
    }

    private fun commit(
        stored: StoredGame,
        state: GameState,
        player: PlayerId,
        command: String,
        actions: List<Entry.Action>,
    ): StoredGame {
        val stateAfterActions = actions.fold(state) { current, action -> current.step(action) }
        var held: StoredGame? = null
        val (outcomes, after) =
            resolveOutcomes(stateAfterActions) { current, resolved ->
                if (
                    stored.botRunner?.pauseAfterPhase != true ||
                        stored.botRunner.paused ||
                        !hasNextPhaseOutcomes(state, current)
                ) {
                    false
                } else {
                    val boundary =
                        append(stored, player, command, actions + resolved, deferPhase = true)
                    val reviewed = BotAutomation.afterCommit(boundary, state, current)
                    if (reviewed.botRunner?.paused == true) {
                        held = reviewed
                        true
                    } else false
                }
            }
        val committed =
            held
                ?: BotAutomation.afterCommit(
                    append(stored, player, command, actions + outcomes),
                    state,
                    after,
                )
        return GameAbandonment.abandonForChaos(
            GameAbandonment.reconcile(stored, committed.recordFinish(after.stage)),
            state = after,
        )
    }

    internal fun continuePhase(stored: StoredGame): StoredGame {
        if (!stored.phaseOutcomesDeferred) return stored
        val (outcomes, state) = resolveOutcomes(stored.state())
        check(outcomes.isNotEmpty()) { "A deferred phase requires unresolved authority outcomes." }
        val completed = append(stored, stored.header.creatorId, CONTINUE_PHASE, outcomes)
        return GameAbandonment.abandonForChaos(
            GameAbandonment.reconcile(stored, completed.recordFinish(state.stage)),
            state = state,
        )
    }

    private fun append(
        stored: StoredGame,
        player: PlayerId,
        command: String,
        entries: List<Entry>,
        deferPhase: Boolean = false,
    ): StoredGame {
        val revision =
            Revision(
                id = stored.revision + 1,
                parent = stored.revision,
                author = player,
                command = command,
                entries = entries.map(TextCodec::print),
                defersPhaseOutcomes = deferPhase,
            )
        val action = entries.firstOrNull() as? Entry.Action
        return stored.copy(
            revisions = stored.revisions + revision,
            submissionVersions =
                if (action?.command is Command.ReturnCard) stored.submissionVersions
                else emptyMap(),
        )
    }

    private fun resolveOutcomes(
        state: GameState,
        defer: (GameState, List<Entry>) -> Boolean = { _, _ -> false },
    ): Pair<List<Entry>, GameState> {
        var current = state
        val outcomes = buildList {
            while (true) {
                val need = (current.prompts().singleOrNull() as? Prompt.System)?.need ?: break
                if (defer(current, this)) break
                val outcome =
                    when (need) {
                        is SystemNeed.Shuffle -> Entry.Shuffle(random.shuffle(need.cards))
                        is SystemNeed.Draw ->
                            GameOutcome.Draw(need.player, need.reference, need.card)
                        is SystemNeed.GameRoll ->
                            GameOutcome.Roll(need.kind, random.roll(need.diceCount), need.players)
                        is SystemNeed.Trade -> {
                            val references =
                                current.playerState(need.owner).hand.map(HandCard::reference)
                            GameOutcome.Trade(
                                need.owner,
                                need.recipient,
                                random.shuffle(references).first(),
                            )
                        }
                    }
                current = current.step(outcome)
                add(outcome)
            }
        }
        return outcomes to current
    }
}

internal const val CONTINUE_PHASE = "continue-phase"

/** An ordinary turn boundary may have a new phase's draws or rolls waiting for authority. */
internal fun hasNextPhaseOutcomes(before: GameState, after: GameState): Boolean =
    (before.stage.isTurnPhase ||
        before.stage == Stage.TOKEN_PURCHASE ||
        before.stage == Stage.TURN_ORDER_TIE) &&
        after.stage.isTurnPhase &&
        before.stage != after.stage &&
        after.prompts().singleOrNull() is Prompt.System

/**
 * The creation transaction records every resolved default, independent of future default changes.
 */
internal fun initialConfiguration(
    creator: PlayerId,
    rules: RuleOptions = RuleOptions(),
): List<Entry.Action> =
    rules.configurationCommands().map { command -> Entry.Action(creator, command) }

internal fun requireCompletedTransaction(state: GameState) {
    require(state.prompts().none { prompt -> prompt is Prompt.System }) {
        "A revision cannot stop before required system outcomes have completed."
    }
    require(
        (state.stage != Stage.SETUP_RETURN && state.stage != Stage.BIDDING) ||
            state.players.values.all { player -> player.capitalBid == null }
    ) {
        "Private bids may enter history only as a complete, revealed batch."
    }
    require(
        state.stage != Stage.TOKEN_PURCHASE ||
            state.players.values
                .filter { player -> player.misery != MiseryStep.CHAOS }
                .all { player -> player.tokenPurchase == null }
    ) {
        "Private token purchases may enter history only as a complete, revealed batch."
    }
}
