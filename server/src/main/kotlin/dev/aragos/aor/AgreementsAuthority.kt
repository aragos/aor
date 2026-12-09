package dev.aragos.aor

/** Table talk changes application metadata. Only engine commands can change the actual game. */
internal object Agreements {
    const val RECEIPT_LIMIT = 64

    /** A history edit begins a fresh negotiation window, even when the turn number repeats. */
    private data class Window(
        val id: String,
        val turn: Int,
        val remaining: List<PlayerId>,
        val opponents: List<PlayerId>,
    ) {
        /** The active sender can answer a counter until the entire Play Cards phase ends. */
        fun responders(offer: AgreementOffer): List<PlayerId> =
            if (
                offer.kind == AgreementKind.PAYOUT &&
                    offer.proposer in opponents &&
                    offer.proposer !in remaining
            ) {
                remaining + offer.proposer
            } else {
                remaining
            }

        fun usedTargets(
            offers: List<AgreementOffer>,
            proposer: PlayerId,
            kind: AgreementKind,
        ): Set<PlayerId> =
            offers
                .filter { it.windowId == id && it.proposer == proposer && it.kind == kind }
                .map(AgreementOffer::target)
                .toSet()

        fun attacks(proposer: PlayerId): List<AgreementAttackTarget> =
            (opponents - proposer).mapNotNull { target ->
                val allies = remaining.count { it != target && it != proposer }.coerceAtMost(2)
                AgreementAttackTarget(target, allies).takeIf { allies > 0 }
            }
    }

    private fun window(game: StoredGame): Window? {
        val state = game.state()
        if (state.stage != Stage.PLAY_CARDS || game.status != GameStatus.ACTIVE) return null
        val turn = checkNotNull(state.turnNumber) { "Ordinary card play requires a turn number." }
        val edit = game.revisions.lastOrNull { it.replaceFrom != null }?.id ?: game.baseRevision
        val opponents = state.turnOrder.filter { state.playerState(it).misery != MiseryStep.CHAOS }
        val remaining = state.turnOrder.drop(state.flow.cursor).filter { it in opponents }
        return Window("$turn/$edit", turn, remaining, opponents)
    }

    fun view(game: StoredGame, viewer: PlayerId?, historical: Boolean = false): AgreementsView {
        val current = if (historical) null else window(game)
        val offers =
            game.agreements.offers
                .filter { it.revision <= game.revision }
                .map { stored ->
                    val offer =
                        if (historical) {
                            stored.copy(
                                responses = stored.responses.filter { it.revision <= game.revision }
                            )
                        } else {
                            stored
                        }
                    val responders =
                        current?.takeIf { it.id == offer.windowId }?.responders(offer).orEmpty()
                    offer.view(viewer, responders)
                }
        val proposer = viewer?.takeIf { current != null && it in current.remaining }
        val payoutTargets =
            if (current != null && proposer != null) {
                current.remaining -
                    proposer -
                    current.usedTargets(game.agreements.offers, proposer, AgreementKind.PAYOUT)
            } else {
                emptyList()
            }
        val attackTargets =
            if (current != null && proposer != null) {
                val used =
                    current.usedTargets(game.agreements.offers, proposer, AgreementKind.ATTACK)
                current.attacks(proposer).filterNot { it.target in used }
            } else {
                emptyList()
            }
        return AgreementsView(
            windowId = current?.id,
            turn = current?.turn,
            remainingPlayers = current?.remaining.orEmpty(),
            scale = current?.let { scale(game) },
            alwaysDecline =
                viewer?.takeUnless { historical }?.let { it in game.agreements.alwaysDecline },
            payoutTargets = payoutTargets,
            attackTargets = attackTargets,
            offers = offers,
        )
    }

    fun apply(game: StoredGame, player: PlayerId, request: AgreementRequest): StoredGame {
        val state = game.agreements
        val receipts = state.receipts[player].orEmpty()
        val receipt = receipts.firstOrNull { it.operationId == request.operationId }
        if (receipt != null) {
            if (receipt != request) throw ServiceFailure(409, "AGREEMENT_OPERATION_REUSED")
            return game
        }
        if (request.expectedRevision != game.revision) throw ServiceFailure(409, "STALE_REVISION")
        if (
            request.expectedAgreementVersion != null &&
                request.expectedAgreementVersion != AgreementService.publicVersion(game)
        ) {
            throw ServiceFailure(409, "STALE_AGREEMENTS")
        }
        val current = window(game)
        val updated =
            if (request.operation == AgreementOperation.PREFERENCE) {
                preference(game, player, request.alwaysDecline == true, current)
            } else {
                if (current == null) {
                    throw ServiceFailure(409, "AGREEMENT_WINDOW_UNAVAILABLE")
                }
                when (request.operation) {
                    AgreementOperation.PROPOSE_PAYOUT,
                    AgreementOperation.PROPOSE_ATTACK -> propose(game, player, request, current)
                    else -> respond(game, player, request, current)
                }
            }
        val next =
            updated.copy(
                receipts = state.receipts + (player to (receipts + request).takeLast(RECEIPT_LIMIT))
            )
        return game.copy(agreements = next).also { it.rememberValidatedState(game.state()) }
    }

    private fun propose(
        game: StoredGame,
        player: PlayerId,
        request: AgreementRequest,
        current: Window,
    ): AgreementState {
        val state = game.agreements
        if (state.offers.any { it.id == request.operationId }) {
            throw ServiceFailure(409, "AGREEMENT_OPERATION_REUSED")
        }
        if (player !in current.remaining) throw ServiceFailure(409, "AGREEMENT_WINDOW_UNAVAILABLE")
        val target = requireNotNull(request.target) { "An agreement proposal requires a target." }
        val payout = request.operation == AgreementOperation.PROPOSE_PAYOUT
        val kind = if (payout) AgreementKind.PAYOUT else AgreementKind.ATTACK
        if (target in current.usedTargets(state.offers, player, kind)) {
            throw ServiceFailure(409, "AGREEMENT_ALREADY_PROPOSED")
        }
        val allies = request.allies ?: 1
        if (
            payout && (target == player || target !in current.remaining) ||
                !payout &&
                    current.attacks(player).none { it.target == target && it.maxAllies >= allies }
        ) {
            throw ServiceFailure(422, "INVALID_AGREEMENT_TARGET")
        }
        val offer =
            AgreementOffer(
                id = request.operationId,
                revision = game.revision,
                windowId = current.id,
                turn = current.turn,
                proposer = player,
                kind = kind,
                target = target,
                size = request.size,
                allies = allies,
                scale = if (payout) scale(game) else null,
            )
        val posted = autoDecline(offer, state.alwaysDecline, current, game.revision)
        return state.copy(offers = state.offers + posted)
    }

    private fun autoDecline(
        offer: AgreementOffer,
        seats: Set<PlayerId>,
        window: Window,
        revision: Int,
    ): AgreementOffer {
        val responders = window.responders(offer)
        val declines =
            responders
                .filter {
                    it in seats && AgreementOperation.DECLINE in offer.operations(it, responders)
                }
                .map { AgreementResponse(it, AgreementOperation.DECLINE, revision) }
        return if (declines.isEmpty()) offer else offer.copy(responses = offer.responses + declines)
    }

    private fun scale(game: StoredGame): PayoutScale =
        PayoutScale.from(
            CommodityPayoutView.forTable(game.state()).flatMap { commodity ->
                commodity.owners.map(CommodityOwnerView::payout)
            }
        )

    private fun respond(
        game: StoredGame,
        player: PlayerId,
        request: AgreementRequest,
        current: Window,
    ): AgreementState {
        val state = game.agreements
        val offer =
            state.offers.firstOrNull { it.id == request.offerId && it.windowId == current.id }
        if (
            offer == null ||
                request.operation !in offer.operations(player, current.responders(offer))
        ) {
            throw ServiceFailure(409, "AGREEMENT_RESPONSE_UNAVAILABLE")
        }
        val response = AgreementResponse(player, request.operation, game.revision, request.size)
        val answered = offer.copy(responses = offer.responses + response)
        val updated =
            if (request.operation == AgreementOperation.COUNTER) {
                autoDecline(answered, state.alwaysDecline, current, game.revision)
            } else {
                answered
            }
        return state.copy(
            offers =
                state.offers.map {
                    if (it.id == offer.id) updated else it
                }
        )
    }

    private fun preference(
        game: StoredGame,
        player: PlayerId,
        decline: Boolean,
        current: Window?,
    ): AgreementState {
        val state = game.agreements
        if (!decline) return state.copy(alwaysDecline = state.alwaysDecline - player)
        val offers =
            state.offers.map { offer ->
                if (current?.id == offer.windowId) {
                    autoDecline(offer, setOf(player), current, game.revision)
                } else {
                    offer
                }
            }
        return state.copy(alwaysDecline = state.alwaysDecline + player, offers = offers)
    }
}
