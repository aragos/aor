package dev.aragos.aor

import java.security.MessageDigest
import java.util.HexFormat
import java.util.UUID

/**
 * One all-automata table's discussion in a forward-only simulation. The caller supplies accepted
 * engine actions and their states. Offers use their own deterministic sequence and consume no
 * engine randomness, turns or command-log entries.
 */
class AgreementSession
@JvmOverloads
constructor(
    private val observer: Observer? = null,
    private val intervention: Intervention? = null,
) {
    /** Optional per-seat decision trace, including a null when the policy has no action. */
    interface Observer {
        fun onNegotiation(work: BotAgreementSeat, request: AgreementRequest?)

        fun onPromisedPlay(work: BotAgreementSeat, command: String?)
    }

    /** A research arm may replace an intended agreement action with another legal response. */
    fun interface Intervention {
        fun choose(work: BotAgreementSeat, baseline: AgreementRequest): AgreementRequest
    }

    private var state = AgreementState()
    private var turn: Int? = null
    private var revision = 0
    private var serial = 0L
    private val digest = MessageDigest.getInstance("SHA-256")
    private val totals = mutableMapOf<String, Int>()
    private val plays = mutableMapOf<PlayerId, MutableList<BotPlayedCard>>()
    private var actorWork: BotAgreementSeat? = null
    private var promised: String? = null

    /**
     * Public agreement operation counts, agreements reaching quorum, and committed promised plays.
     */
    val counts: Map<String, Int>
        get() = totals.toSortedMap()

    /** SHA-256 of the ordered, LF-terminated public negotiation records; safe to sample midgame. */
    val discussionDigest: String
        get() = HexFormat.of().formatHex((digest.clone() as MessageDigest).digest())

    /**
     * Settle the discussion before selecting an engine action. [step] counts ordinary actions
     * preceding this decision, across all seats. A play made now follows all replies at step + 1.
     */
    fun prepare(game: GameState, step: Int) {
        actorWork = null
        promised = null
        val window = Agreements.window(game, edit = 0) ?: return
        if (window.turn != turn) {
            turn = window.turn
            state = AgreementState()
            plays.clear()
        }
        revision = step + 1
        val scores = BotAgreementSeat.scores(game)
        val cards = mutableMapOf<PlayerId, List<AgreementCardProspect>>()
        val actor =
            (game.prompts().singleOrNull() as? Prompt.SinglePlayer)
                ?.takeIf { it.choice == "play-cards" }
                ?.player
        // The browser submits the first interested seat's action, refreshes everyone and restarts
        // from seat one. Only public terms change between these scans of the same board.
        do {
            var changed = false
            for (seat in game.playerIds) {
                val view = Agreements.view(state, seat, window, revision)
                val work =
                    BotAgreementSeat.current(
                        seat,
                        view,
                        seat == actor,
                        scores,
                        { cards.getOrPut(seat) { CardGame.agreementProspects(game, seat) } },
                        { plays[seat].orEmpty() },
                    ) ?: continue
                if (work.playing) actorWork = work
                val baseline = BotAgreementDecisions.negotiate(work, UUID(0L, serial + 1), revision)
                val request = baseline?.let { intervention?.choose(work, it) ?: it }
                observer?.onNegotiation(work, request)
                if (request != null) {
                    require(
                        request.operationId == baseline.operationId &&
                            request.expectedRevision == revision
                    ) {
                        "An agreement intervention must keep the baseline action's ID and revision."
                    }
                    recordNegotiation(window, work, request)
                    changed = true
                    break
                }
            }
        } while (changed)
    }

    /** Return the same promised command as the browser worker on an ordinary card decision. */
    fun promisedPlay(actor: PlayerId): String? {
        val work = actorWork?.takeIf { it.seat == actor } ?: return null
        promised = BotAgreementDecisions.promisedPlay(work)
        observer?.onPromisedPlay(work, promised)
        return promised
    }

    /** Observe an accepted card play's public effect even when the underlying policy chose it. */
    fun record(before: GameState, action: Entry.Action, after: GameState) {
        if (before.stage != Stage.PLAY_CARDS || action.command !is CardCommand.PlayCard) return
        val event =
            HistoryEvents.projectAll("${revision + 1}:0", before, after, action, viewer = null)
                .first { it.kind == HistoryEventKind.PLAY_CARD }
        plays.getOrPut(action.actor) { mutableListOf() }.add(playedCard(event))
        if (actorWork?.seat == action.actor && promised == action.command.toText()) {
            count("PROMISED_PLAY")
        }
    }

    private fun count(key: String) {
        totals[key] = (totals[key] ?: 0) + 1
    }

    private fun recordNegotiation(
        window: Agreements.Window,
        work: BotAgreementSeat,
        request: AgreementRequest,
    ) {
        val previous = work.table.offers.firstOrNull { it.id == request.offerId }
        state = Agreements.update(state, work.seat, request, window)
        val offerId = request.offerId ?: request.operationId
        val offer = state.offers.first { it.id == offerId }
        serial++
        count(request.operation.name)
        if (previous?.agreed != true && offer.view(null, emptyList()).agreed) {
            count("AGREED_${offer.kind.name}")
        }
        // Include frozen dollar ranges and both sides' terms. UUIDs use the local write order;
        // all other fields are bounded identifiers, enums or numbers and cannot contain spaces.
        val fields =
            listOf(
                window.id,
                revision,
                work.seat,
                request.operationId,
                request.operation,
                offerId,
                request.target,
                request.size,
                request.allies,
                offer.scale?.ranges?.let(::rangeDigestField),
            )
        digest.update(fields.joinToString(" ", postfix = "\n").toByteArray(Charsets.UTF_8))
    }

    private fun rangeDigestField(ranges: Map<PayoutSize, PayoutRange>): String =
        PayoutSize.entries.joinToString(",") { size ->
            ranges[size]?.let { "${it.min}-${it.max}" } ?: "-"
        }
}
