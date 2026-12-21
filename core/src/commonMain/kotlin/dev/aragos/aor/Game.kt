package dev.aragos.aor

import kotlinx.collections.immutable.toPersistentList

const val RULES_VERSION = "ah1996-three-epoch-5"
const val LEGACY_RULES_VERSION = "ah1996-three-epoch-4"
const val DATA_VERSION = "ah1996-catalog-16"

/**
 * A registered participant, independent of their capital or creator role.
 *
 * [id] is a stable log identifier. [name] is a nonblank display name of at most 60 characters; the
 * application trims user input before registration.
 */
data class Player(val id: PlayerId, val name: String) {
    init {
        require(name.isNotBlank()) { "Player name must not be blank." }
        require(name.length <= 60) { "Player name must contain at most 60 characters." }
    }
}

/**
 * Immutable registration order and compatibility versions for an authoritative game log.
 *
 * [creatorId] identifies the registered player authorized to configure and start this game; it is
 * independent of the player's position in [players].
 */
data class GameHeader(
    val players: List<Player>,
    val creatorId: PlayerId,
    val rulesVersion: String = RULES_VERSION,
    val dataVersion: String = DATA_VERSION,
    /**
     * First turn offering Renaissance before Draw Card. Upgrades retain historical timing and
     * activate after the latest historical turn, preserving current and rewound recorded draws.
     */
    val drawRenaissanceFromTurn: Int = 1,
    /**
     * First turn when only dark pieces can block Caravan. Null retains the historical full province
     * rule for every turn, including when replaying older exported logs.
     */
    val darkCaravanFromTurn: Int? = 1,
    /** First turn with automatic Chaos ordering. Null retains the ordering of older exports. */
    val automaticChaosOrderFromTurn: Int? = 1,
    /** Deal all opening candidates before returns. Older recorded deals interleave both actions. */
    val parallelOpeningReturns: Boolean = true,
    /** First turn counting event rebuilds for the bonus. Null preserves pre-correction exports. */
    val eventRebuildBonusFromTurn: Int? = 1,
) {
    /**
     * The eight-argument Java constructor replays frozen campaign fixtures under their old rule.
     */
    constructor(
        players: List<Player>,
        creatorId: PlayerId,
        rulesVersion: String,
        dataVersion: String,
        drawRenaissanceFromTurn: Int,
        darkCaravanFromTurn: Int?,
        automaticChaosOrderFromTurn: Int?,
        parallelOpeningReturns: Boolean,
    ) : this(
        players,
        creatorId,
        rulesVersion,
        dataVersion,
        drawRenaissanceFromTurn,
        darkCaravanFromTurn,
        automaticChaosOrderFromTurn,
        parallelOpeningReturns,
        eventRebuildBonusFromTurn = null,
    )

    init {
        require(players.size in 3..6) { "A game requires 3 through 6 players." }
        require(players.map(Player::id).distinct().size == players.size) {
            "Registered player ids must be unique."
        }
        require(players.any { player -> player.id == creatorId }) {
            "The game creator must be a registered player."
        }
        require(rulesVersion in setOf(RULES_VERSION, LEGACY_RULES_VERSION)) {
            "Unsupported rules version: $rulesVersion."
        }
        require(drawRenaissanceFromTurn > 0) {
            "The Draw Card Renaissance activation turn must be positive."
        }
        require(darkCaravanFromTurn == null || darkCaravanFromTurn > 0) {
            "The Caravan activation turn must be positive when set."
        }
        require(automaticChaosOrderFromTurn == null || automaticChaosOrderFromTurn > 0) {
            "The automatic Chaos ordering activation turn must be positive when set."
        }
        require(eventRebuildBonusFromTurn == null || eventRebuildBonusFromTurn > 0) {
            "The event rebuild bonus activation turn must be positive when set."
        }
        CatalogVersion.fromWire(dataVersion)
    }
}

/**
 * Authoritative player-owned information; projections determine what another player may see.
 *
 * [tokenPurchase] is the signed amount submitted for the current turn, hidden until all players
 * submit. Its absolute amount is paid and only a positive amount buys expansion tokens.
 */
data class PlayerState(
    val player: Player,
    val hand: List<HandCard> = emptyList(),
    val capitalBid: Int? = null,
    val tokenPurchase: Int? = null,
    val capital: String? = null,
    val cash: Int = 40,
    val stockTokens: Int = 36,
    val poolTokens: Int = 0,
    /** Cash recorded after the current turn's token purchase. */
    val writtenCash: Int = 40,
    val misery: MiseryStep = MiseryStep.ZERO,
    val ships: ShippingCapability = ShippingCapability.NONE,
    val advances: PlayerAdvances = PlayerAdvances(),
    /** Turn of the last paid shipping upgrade; advance-driven fleet changes do not count. */
    val lastShipUpgradeTurn: Int? = null,
    val miseryReliefUsage: MiseryReliefUsage? = null,
)

/**
 * Pure engine state. Every registered player has an empty hand before the initial deal.
 *
 * [turnNumber] is null during setup and begins at 1 after all capitals are chosen.
 * [turnOrderSelection] ranks purchases for the current turn independently of capital choice.
 */
data class GameState(
    val header: GameHeader,
    val currentEpoch: Epoch = Epoch.ONE,
    val rules: RuleOptions = RuleOptions(),
    val deckHistory: DeckHistory = DeckHistory(),
    val stage: Stage = Stage.CONFIGURATION,
    val deck: List<String> = emptyList(),
    val players: Map<PlayerId, PlayerState> =
        header.players.associate { player ->
            player.id to PlayerState(player = player)
        },
    val effects: CardTurnEffects = CardTurnEffects(),
    /**
     * Physical card IDs revealed by play or Master Art discard, rebuilt by replay. Recurring cards
     * reset at each epoch shuffle; square cards remain excluded from public availability.
     */
    val publiclyDiscardedCards: Set<String> = emptySet(),
    val activeWar: WarState? = null,
    val voids: CardVoids = CardVoids(),
    val board: BoardState =
        BoardState(
            definition = CatalogVersion.fromWire(header.dataVersion).mapDefinition(rules.map)
        ),
    val flow: TurnFlow = TurnFlow(),
    val endingTriggered: Boolean = false,
    val entryCount: Int = 0,
    val activityStart: Int = 0,
    /**
     * Entry ordinal opening the current decision; replay-derived, never a private draft revision.
     */
    val decisionStart: Int = 0,
    val adjustments: Map<Commodity, List<CommodityAdjustment>> = emptyMap(),
    val capitalSelection: CapitalSelection = CapitalSelection(),
    val turnNumber: Int? = null,
    val turnOrderSelection: TurnOrderSelection = TurnOrderSelection(),
    /** Bounded simultaneous reveals, oldest first, reconstructed from commands during replay. */
    internal val recentTokenPurchases: List<Map<PlayerId, Int>> = emptyList(),
) {
    /** Derived board queries are shared only within this immutable game snapshot. */
    internal val boardContext: BoardRulesContext by lazy { BoardGame.context(this) }
    /** Card resolution and previews reuse the exact inputs from this immutable snapshot. */
    internal val cardContext: CardContext by lazy { buildCardContext() }
    internal val commonView: GameView.Common by lazy { GameView.Common(this) }

    val catalog: CatalogConfiguration by lazy {
        CatalogConfiguration(playerIds.size, rules, CatalogVersion.fromWire(header.dataVersion))
    }

    /** The current turn's scoring rule, or the opening turn's rule during setup. */
    val rebuiltMarkerBonus: RebuiltMarkerBonus
        get() {
            val first = header.eventRebuildBonusFromTurn ?: return RebuiltMarkerBonus.EXCLUDE
            return if ((turnNumber ?: 1) >= first) {
                RebuiltMarkerBonus.INCLUDE
            } else {
                RebuiltMarkerBonus.EXCLUDE
            }
        }

    val playerIds: List<PlayerId>
        get() = header.players.map(Player::id)

    val capitalOrder: List<PlayerId>
        get() = capitalSelection.order

    val turnOrder: List<PlayerId>
        get() = if (turnOrderSelection.isResolved) turnOrderSelection.order else emptyList()

    val orderBoxes: Map<PlayerId, Int>
        get() = if (turnOrder.isEmpty()) emptyMap() else OrderBoxes.forOrder(turnOrder)

    val availableCapitals: List<String>
        get() {
            val assigned = players.values.mapNotNull(PlayerState::capital)
            return catalog.capitals.filterNot(assigned::contains)
        }

    fun prompts(): List<Prompt> {
        val need =
            pendingShuffle()?.let { request ->
                SystemNeed.Shuffle(request.cards, request.purpose)
            }
                ?: pendingDraw()
                ?: pendingRoll()?.let { decision ->
                    SystemNeed.GameRoll(decision.kind, decision.diceCount, decision.players)
                }
        if (need != null) return listOf(Prompt.System(need))

        val primary = TurnEngine.prompt(this) ?: stage.prompt(this)
        val earlyBids =
            if (stage == Stage.SETUP_RETURN) {
                SetupDeal.bidPrompt(this).takeIf { it.players.isNotEmpty() }
            } else null
        return listOfNotNull(primary, earlyBids)
    }

    fun playerPrompts(): List<Prompt.PlayerDecision> =
        prompts().filterIsInstance<Prompt.PlayerDecision>()

    fun sealedPrompt(): Prompt.MultiPlayer? =
        playerPrompts().filterIsInstance<Prompt.MultiPlayer>().singleOrNull { it.batchesActions }

    /** Draw requests share card references and validation across setup and repeatable turns. */
    internal fun pendingDraw(): SystemNeed.Draw? {
        if (pendingShuffle() != null) return null
        val owner =
            if (stage == Stage.INITIAL_DRAW) {
                SetupDeal.nextPlayer(this) ?: return null
            } else {
                (flow.decisions.lastOrNull() as? DrawDecision)?.owner ?: return null
            }
        return SystemNeed.Draw(owner, nextHandReference(), SetupDeal.nextCard(this) ?: return null)
    }

    /** Capital tie dice and interrupted turn dice use one request and recorded-outcome contract. */
    internal fun pendingRoll(): TurnDecision.Roll? =
        if (stage == Stage.CAPITAL_TIE) {
            CapitalTieDecision(capitalSelection.ties.first().players)
        } else {
            flow.decisions.lastOrNull() as? TurnDecision.Roll
        }

    // Derived queries belong to this immutable snapshot, outside equality and recorded state.
    // Each seat is computed only when requested. Copies own new caches, including sealed choices.
    private val choicesByPlayer by lazy {
        players.keys.associateWith { player ->
            lazy {
                val choices =
                    if (stage.isTurnPhase || flow.decisions.isNotEmpty()) {
                        TurnEngine.choices(this, player)
                    } else {
                        stage.legalChoices(state = this, player = player)
                    }
                choices.copy(commands = choices.commands.toPersistentList())
            }
        }
    }

    fun legalChoices(player: PlayerId): LegalChoices {
        playerState(player)
        return checkNotNull(choicesByPlayer[player]) {
                "A registered player requires an owned legal-choice query: $player."
            }
            .value
    }

    // Both views of the active seat share these immutable quotes for this snapshot.
    private val expansionQuotes by lazy { ExpansionProjection.quotes(this) }

    internal fun expansionQuotesFor(viewer: PlayerId?): ExpansionProjection.Quotes =
        if (stage == Stage.EXPANSION && viewer != null && viewer == flow.actor) {
            expansionQuotes
        } else {
            ExpansionProjection.Quotes.EMPTY
        }

    fun viewForPlayer(player: PlayerId): GameView =
        GameView.forViewer(state = this, viewer = playerState(player))

    /**
     * Seat-safe decision facts without unrelated help/inspection projections. Offers for the live
     * decision have the same legality and consequences as [viewForPlayer].
     */
    fun viewForDecision(player: PlayerId): GameView =
        GameView.forViewer(state = this, viewer = playerState(player), decisionOnly = true)

    /** Public facts and reference data, without a seat, private hand, or actionable offers. */
    fun publicView(): GameView = GameView.forViewer(state = this, viewer = null)

    fun step(entry: Entry): GameState = transition(entry).state

    /** Receipts are derived during replay and are never persisted as a second game truth. */
    fun transition(entry: Entry): GameTransition {
        val receipts = mutableListOf<EffectReceipt>()
        val applied = entry.applyTo(this)
        val next = TurnEngine.normalise(applied, receipts::add).copy(entryCount = entryCount + 1)
        val changed =
            next.stage != stage || next.flow.actor != flow.actor || next.turnNumber != turnNumber
        val decisionChanged =
            changed ||
                next.flow.purchaseStep != flow.purchaseStep ||
                next.flow.decisions != flow.decisions ||
                next.decisionPrompt() != decisionPrompt()
        val resolved =
            next.copy(
                activityStart = if (changed) entryCount + 1 else activityStart,
                decisionStart = if (decisionChanged) entryCount + 1 else decisionStart,
            )
        return GameTransition(resolved, applied, receipts.toList())
    }

    /** Private batch readiness changes eligibility without replacing the shared decision. */
    private fun decisionPrompt(): Prompt? =
        when (val prompt = prompts().firstOrNull()) {
            is Prompt.MultiPlayer ->
                if (prompt.batchesActions) prompt.copy(players = emptyList()) else prompt
            else -> prompt
        }

    /** Looks up a registered [player] without exposing nullable player state to rule handlers. */
    fun playerState(player: PlayerId): PlayerState =
        players[player] ?: throw RuleViolation(ViolationCode.UNKNOWN_PLAYER, listOf(player.value))

    internal fun updatePlayer(
        player: PlayerId,
        update: (PlayerState) -> PlayerState,
    ): GameState = copy(players = players + (player to update(playerState(player))))

    /** Publishes the ranking after the complete bid batch has been accepted. */
    internal fun beginCapitalSelection(selection: CapitalSelection): GameState {
        checkRule(stage == Stage.BIDDING, ViolationCode.WRONG_PHASE)
        return advanceCapitalSelection(selection)
    }

    /** Applies [rolls] only to the pending capital tie in the capital tie stage. */
    internal fun resolveCapitalTie(rolls: Map<PlayerId, DieRoll>): GameState {
        checkRule(stage == Stage.CAPITAL_TIE, ViolationCode.WRONG_PHASE)
        return advanceCapitalSelection(capitalSelection.resolveNextTie(rolls))
    }

    private fun advanceCapitalSelection(selection: CapitalSelection): GameState =
        copy(
            capitalSelection = selection,
            stage = if (selection.isResolved) Stage.CAPITAL_CHOICE else Stage.CAPITAL_TIE,
        )
}
