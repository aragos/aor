package dev.aragos.aor

/** Deterministic opening distribution; every random permutation is supplied by the authority. */
internal object SetupDeal {
    fun initialCards(state: GameState): List<String> = state.rules.cardsForEpoch(Epoch.ONE)

    /** Validate the supply of distinct, eligible cards before any opening draws. */
    fun validate(state: GameState) {
        checkRule(
            state.rules.supportsInitialDeal(
                state.playerIds.size,
                state.header.parallelOpeningReturns,
            ),
            ViolationCode.INSUFFICIENT_INITIAL_CARDS,
        )
    }

    /** Setup allocates consecutive draw occurrences, including each subsequently returned card. */
    fun nextPlayer(state: GameState): PlayerId? {
        val cardsPerPlayer = if (state.rules.drawThreeKeepTwo) 3 else 1
        return state.playerIds.getOrNull((state.deckHistory.nextDraw - 1) / cardsPerPlayer)
    }

    fun hasOpeningChoice(state: GameState, player: PlayerId): Boolean =
        state.playerState(player).hand.size == 3

    private fun returningPlayers(state: GameState): List<PlayerId> =
        state.playerIds.filter { hasOpeningChoice(state, it) }

    fun returnPrompt(state: GameState): Prompt.PlayerDecision =
        if (state.header.parallelOpeningReturns) {
            Prompt.MultiPlayer(returningPlayers(state), "return-card", batchesActions = false)
        } else {
            Prompt.SinglePlayer(returningPlayers(state).single(), "return-card")
        }

    fun canBid(state: GameState, player: PlayerId): Boolean =
        state.stage == Stage.BIDDING ||
            (state.stage == Stage.SETUP_RETURN && state.playerState(player).hand.size == 2)

    fun bidPrompt(state: GameState): Prompt.MultiPlayer =
        Prompt.MultiPlayer(
            players =
                state.playerIds.filter { player ->
                    canBid(state, player) && state.playerState(player).capitalBid == null
                },
            choice = "bid-capital",
        )

    /** Filtering only the opening deal leaves excluded physical cards in the draw pile. */
    fun nextCard(state: GameState): String? =
        if (state.stage == Stage.INITIAL_DRAW) {
            state.deck.firstOrNull { id ->
                state.rules.initialCard.accepts(CardData.definition(id))
            }
        } else {
            state.deck.firstOrNull()
        }

    fun afterInitialDraw(state: GameState): GameState {
        val dealComplete = nextPlayer(state) == null
        if (!state.rules.drawThreeKeepTwo) {
            return if (dealComplete) state.copy(stage = Stage.BIDDING) else state
        }
        val readyToReturn =
            if (state.header.parallelOpeningReturns) dealComplete
            else state.playerIds.any { hasOpeningChoice(state, it) }
        return if (readyToReturn) state.copy(stage = Stage.SETUP_RETURN) else state
    }

    fun afterReturnShuffle(state: GameState): Stage =
        when {
            state.header.parallelOpeningReturns &&
                state.playerIds.any { hasOpeningChoice(state, it) } -> Stage.SETUP_RETURN
            nextPlayer(state) != null -> Stage.INITIAL_DRAW
            else -> Stage.BIDDING
        }

    fun returnCard(state: GameState, actor: PlayerId, reference: String): GameState {
        checkRule(state.stage == Stage.SETUP_RETURN, ViolationCode.WRONG_PHASE)
        checkRule(hasOpeningChoice(state, actor), ViolationCode.WRONG_PLAYER)
        val hand = state.playerState(actor).hand
        val card =
            hand.singleOrNull { it.reference == reference }
                ?: throw RuleViolation(ViolationCode.INVALID_CARD_RETURN)
        val cards = state.deck + card.definition.id
        return state
            .updatePlayer(actor) { owner ->
                owner.copy(hand = hand.filterNot { it.reference == reference })
            }
            .copy(
                stage = Stage.SHUFFLE,
                deck = emptyList(),
                deckHistory =
                    state.deckHistory.copy(
                        pendingShuffle = ShuffleRequest(cards, ShufflePurpose.SETUP_RETURN)
                    ),
            )
    }
}
