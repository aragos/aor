package dev.aragos.aor.training

import dev.aragos.aor.DieRoll
import dev.aragos.aor.Entry
import dev.aragos.aor.ExpansionBonusProjection
import dev.aragos.aor.ExpansionBonusView
import dev.aragos.aor.FinalAdvanceGuard
import dev.aragos.aor.GameHeader
import dev.aragos.aor.GameOutcome
import dev.aragos.aor.GameState
import dev.aragos.aor.GameTransition
import dev.aragos.aor.GameView
import dev.aragos.aor.HandCard
import dev.aragos.aor.Player
import dev.aragos.aor.PlayerId
import dev.aragos.aor.Prompt
import dev.aragos.aor.ScoreView
import dev.aragos.aor.Stage
import dev.aragos.aor.SystemNeed
import dev.aragos.aor.TextCodec
import dev.aragos.aor.TokenPurchaseOfferView
import dev.aragos.aor.ai.BotCandidate
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotModel
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.BotObservations
import dev.aragos.aor.ai.BotPolicy
import dev.aragos.aor.ai.LocalTokenNeighborMixture
import dev.aragos.aor.ai.TokenNeighborQuote
import java.util.concurrent.CancellationException
import kotlin.random.Random

/** A simulated policy has the same observation-only access as a browser-hosted opponent. */
data class Competitor(val model: BotModel, val difficulty: BotDifficulty = BotDifficulty.NORMAL)

/** The sealed batch shares one command-index seed base; seat indices are zero-based. */
internal fun simulationPolicySeed(gameSeed: Int, batchStartNumber: Int, seat: Int): Int =
    gameSeed xor (batchStartNumber * 65537 + seat * 8191)

/**
 * One ordinary actor-visible decision. [number] is the zero-based game command index and [seed] is
 * the unchanged baseline-policy seed, not the authority's chance stream or a learned feature.
 * [batchStartNumber] identifies the common pre-commit seed base for a sealed batch. It differs from
 * [number] for later actors in that batch and is provenance, never an observation feature.
 */
data class SimulationDecision
@JvmOverloads
constructor(
    val number: Int,
    val seat: Int,
    val seed: Int,
    val view: GameView,
    val observation: BotObservation,
    val batchStartNumber: Int = number,
    /** Explicit actor-only quote capability; absent from every ordinary controller input. */
    val tokenQuote: TokenNeighborQuote? = null,
    /** Public bonus eligibility for controllers registered to compare Expansion awards. */
    val expansionBonus: ExpansionBonusView? = null,
)

/** Explicit experiment-only policy extension; null retains the ordinary baseline command. */
fun interface SimulationController {
    /** Avoid projecting a full owner view for decisions this controller leaves to the baseline. */
    fun controls(decision: String): Boolean = true

    /** A controller that reads only live decision fields can reuse the observation's owner view. */
    fun usesDecisionViewOnly(): Boolean = false

    fun tokenNeighborMixture(): LocalTokenNeighborMixture? = null

    fun usesExpansionBonus(): Boolean = false

    /** Observation-only receipt, delivered after authority admission and never used to select. */
    fun acceptedTokenQuote(admission: SimulationTokenQuoteAdmission) = Unit

    fun choose(decision: SimulationDecision): String?
}

/** The original input and the exact augmented owner projection retained for decision tracing. */
data class SimulationTokenQuoteAdmission(
    val command: String,
    val quote: TokenPurchaseOfferView,
    val original: BotObservation,
    val acceptedView: GameView,
    val accepted: BotObservation,
    val candidate: BotCandidate,
)

/**
 * Optional inspection sink, never a policy input. [seat] is the zero-based registration index.
 * Decision views contain public information and only that seat's hand. Authority entries are
 * delivered separately after replay verification, including private outcomes needed for replay.
 */
interface SimulationTrace {
    val seat: Int

    /**
     * [number] and [commandEntryIndex] are zero-based. [snapshotEntryCount] identifies the common
     * pre-batch state for sealed choices, before any action in that batch is committed.
     */
    fun decision(
        number: Int,
        snapshotEntryCount: Int,
        commandEntryIndex: Int,
        view: GameView,
        observation: BotObservation,
        chosen: BotCandidate,
        model: BotModel,
    )

    fun verified(header: GameHeader, entries: List<String>)
}

/**
 * Native research inspection only, separate from every policy/controller input. Implementations
 * must publish only the selected seat's public/own projection. Called after choice and before
 * applying that exact action; it may neither select commands nor advance the authority.
 */
interface SimulationStateObserver {
    val seat: Int

    fun chosen(state: GameState, number: Int, observation: BotObservation, command: String)
}

/** Public coverage facts; no actual hidden hand or deck order is retained in training reports. */
data class GameCoverage(
    val decisions: Map<String, Int>,
    val families: Map<String, Int>,
    val playedCards: Set<String>,
    val capitals: Set<String>,
    val epochs: Set<Int>,
    val features: Set<String>,
) {
    companion object {
        internal val EMPTY =
            GameCoverage(emptyMap(), emptyMap(), emptySet(), emptySet(), emptySet(), emptySet())
    }
}

private class GameCoverageRecorder {
    private val decisions = mutableMapOf<String, Int>()
    private val families = mutableMapOf<String, Int>()
    private val cards = mutableSetOf<String>()
    private val capitals = mutableSetOf<String>()
    private val epochs = mutableSetOf<Int>()
    private val features = mutableSetOf<String>()

    fun observe(
        state: GameState,
        actor: PlayerId,
        observation: BotObservation,
        choice: BotCandidate,
    ) {
        observation.candidates.flatMapTo(features) { it.features.keys }
        decisions[observation.decision] = (decisions[observation.decision] ?: 0) + 1
        families[choice.family] = (families[choice.family] ?: 0) + 1
        if (choice.command.startsWith("play ")) {
            val reference = choice.command.split(' ').getOrNull(1)
            state
                .playerState(actor)
                .hand
                .firstOrNull { it.reference == reference }
                ?.let {
                    cards.add(it.definition.id)
                }
        }
    }

    fun observeBoard(state: GameState) {
        state.players.values.mapNotNullTo(capitals) { it.capital }
        epochs.add(state.currentEpoch.number)
    }

    fun snapshot(): GameCoverage =
        GameCoverage(
            decisions = decisions.toSortedMap(),
            families = families.toSortedMap(),
            playedCards = cards.toSortedSet(),
            capitals = capitals.toSortedSet(),
            epochs = epochs.toSortedSet(),
            features = features.toSortedSet(),
        )
}

data class SimulatedGame(
    val configuration: String,
    val seed: Int,
    val steps: Int,
    val scores: List<ScoreView>,
    val coverage: GameCoverage,
    val elapsedMillis: Long,
) {
    /** Win share assigns tied winners equal credit and gives an all-Chaos game no winner. */
    fun winShare(seat: Int): Double =
        if (!scores[seat].winner) 0.0 else 1.0 / scores.count(ScoreView::winner)

    /** Normalized rank is secondary to wins and handles eliminated players explicitly. */
    fun rankReward(seat: Int): Double {
        val score = scores[seat].total ?: return 0.0
        val others = scores.filterIndexed { index, _ -> index != seat }
        return others.sumOf { other ->
            val otherScore = other.total
            when {
                otherScore == null || score > otherScore -> 1.0
                score == otherScore -> 0.5
                else -> 0.0
            }
        } / others.size
    }

    fun reward(seat: Int): Double = 0.8 * winShare(seat) + 0.2 * rankReward(seat)
}

/**
 * In-memory authority for offline experiments. It uses the production rules and records sampled
 * outcomes through ordinary engine entries. No policy receives this authority's state or RNG. When
 * [recordCoverage] is disabled, the returned coverage is empty. Replay and explicit observers still
 * record the same actions.
 */
class Simulation(
    private val maxDecisions: Int = 12000,
    private val recordCoverage: Boolean = true,
) {
    fun play(
        configuration: TrainingConfiguration,
        seed: Int,
        competitors: List<Competitor>,
        deadlineNanos: Long = Long.MAX_VALUE,
        verifyReplay: Boolean = false,
        trace: SimulationTrace? = null,
        controllers: Map<Int, SimulationController> = emptyMap(),
        stateObserver: SimulationStateObserver? = null,
        finalAdvanceGuards: Map<Int, FinalAdvanceGuard> = emptyMap(),
        /**
         * Offline accounting receives applied entries. It cannot select commands or change state.
         */
        observeTransition: ((GameState, Entry, GameTransition) -> Unit)? = null,
    ): SimulatedGame {
        require(competitors.size == configuration.playerCount) {
            "Every simulated seat requires one competitor."
        }
        require(trace == null || trace.seat in competitors.indices) {
            "A simulation trace requires a registered seat."
        }
        require(controllers.keys.all { it in competitors.indices }) {
            "A simulation controller requires a registered seat."
        }
        require(finalAdvanceGuards.keys.all { it in competitors.indices }) {
            "A final advance guard requires a registered seat."
        }
        require(stateObserver == null || stateObserver.seat in competitors.indices) {
            "A simulation state observer requires a registered seat."
        }
        val controlled = controllers.toMap()
        checkDeadline(deadlineNanos)
        val started = System.nanoTime()
        val random = Random(seed)
        val entries = if (verifyReplay || trace != null) mutableListOf<Entry>() else null
        val players =
            (1..configuration.playerCount).map { number ->
                Player(PlayerId("p$number"), "Training $number")
            }
        var state = GameState(GameHeader(players, players.first().id))
        for (command in configuration.rules.configurationCommands()) {
            val entry = Entry.Action(players.first().id, command)
            entries?.add(entry)
            state = state.step(entry)
        }
        val start = TextCodec.parseAction("start", state, actor = players.first().id)
        entries?.add(start)
        state = state.step(start)
        state = resolve(state, random, entries, observeTransition)
        val coverage = if (recordCoverage) GameCoverageRecorder() else null
        var step = 0
        while (state.stage != Stage.FINISHED) {
            checkDeadline(deadlineNanos)
            check(step < maxDecisions) {
                "Game $seed (${configuration.id}) exceeded $maxDecisions decisions at " +
                    "${state.stage}: ${state.prompts()}."
            }
            val prompt =
                checkNotNull(state.prompts().singleOrNull()) {
                    "A running game requires one decision: ${configuration.id}/$seed."
                }
            val (actors, decision) =
                when (prompt) {
                    is Prompt.SinglePlayer -> listOf(prompt.player) to prompt.choice
                    is Prompt.MultiPlayer -> prompt.players to prompt.choice
                    is Prompt.System ->
                        error("Training authority must resolve system requests first.")
                }
            // All sealed choices use the same pre-batch state, before any other amount is applied.
            val actions = actors.mapIndexed { actorIndex, actor ->
                val seat = players.indexOfFirst { it.id == actor }
                val competitor = competitors[seat]
                val decisionView = state.viewForDecision(actor)
                val observation =
                    BotObservations.from(
                        decisionView,
                        state.legalChoices(actor),
                        actor,
                        decision,
                        rulesVersion = state.header.rulesVersion,
                    )
                val policySeed = simulationPolicySeed(seed, step, seat)
                val controller = controlled[seat]?.takeIf { it.controls(observation.decision) }
                val view = controller?.let {
                    if (it.usesDecisionViewOnly()) decisionView else state.viewForPlayer(actor)
                }
                val tokenQuotes =
                    SimulationTokenQuotes.create(
                        state,
                        actor,
                        view,
                        observation,
                        controller?.tokenNeighborMixture(),
                    )
                val command =
                    controller?.choose(
                        SimulationDecision(
                            number = step + actorIndex,
                            seat = seat,
                            seed = policySeed,
                            view =
                                checkNotNull(view) {
                                    "An explicit controller requires the ordinary decision view."
                                },
                            observation = observation,
                            batchStartNumber = step,
                            tokenQuote = tokenQuotes?.capability,
                            expansionBonus =
                                if (
                                    observation.decision == "expand" &&
                                        controller.usesExpansionBonus()
                                ) {
                                    ExpansionBonusProjection.from(state)
                                } else null,
                        )
                    )
                val accepted =
                    if (command != null && observation.candidates.none { it.command == command }) {
                        requireNotNull(tokenQuotes) {
                                "An experiment controller must select one of its ordinary offered commands."
                            }
                            .admit(command)
                    } else null
                val acceptedObservation = accepted?.accepted ?: observation
                val ordinary =
                    if (command == null) {
                        BotPolicy.chooseCandidate(
                            observation = observation,
                            difficulty = competitor.difficulty,
                            seed = policySeed,
                            model = competitor.model,
                        )
                    } else {
                        requireNotNull(
                            acceptedObservation.candidates.singleOrNull { it.command == command }
                        ) {
                            "An experiment controller must select one of its ordinary offered commands."
                        }
                    }
                val guardedCommand =
                    finalAdvanceGuards[seat]
                        ?.takeIf {
                            observation.decision == "purchase-advances" &&
                                ordinary.command == "pass"
                        }
                        ?.choose(state, view ?: state.viewForPlayer(actor), actor, ordinary.command)
                val candidate =
                    guardedCommand?.let { command ->
                        acceptedObservation.candidates.firstOrNull { it.command == command }
                    } ?: ordinary
                if (trace != null && trace.seat == seat) {
                    val snapshotEntryCount =
                        checkNotNull(entries) {
                                "A traced simulation requires canonical entry recording."
                            }
                            .size
                    trace.decision(
                        number = step + actorIndex,
                        snapshotEntryCount = snapshotEntryCount,
                        commandEntryIndex = snapshotEntryCount + actorIndex,
                        view = accepted?.acceptedView ?: decisionView,
                        observation = acceptedObservation,
                        chosen = candidate,
                        model = competitor.model,
                    )
                }
                if (accepted != null) controller?.acceptedTokenQuote(accepted)
                coverage?.observe(state, actor, observation, candidate)
                val action = TextCodec.parseAction(candidate.command, state, actor = actor)
                if (stateObserver?.seat == seat) {
                    stateObserver.chosen(
                        state,
                        step + actorIndex,
                        acceptedObservation,
                        candidate.command,
                    )
                }
                action
            }
            for (action in actions) {
                try {
                    entries?.add(action)
                    state = step(state, action, observeTransition)
                } catch (failure: Exception) {
                    throw IllegalStateException(
                        "Rejected ${action.toText()} in ${configuration.id}/$seed at " +
                            "${state.stage}: ${state.prompts()}.",
                        failure,
                    )
                }
                step++
            }
            state = resolve(state, random, entries, observeTransition)
            coverage?.observeBoard(state)
        }
        if (entries != null) {
            val canonical = entries.map(Entry::toText)
            val replayed =
                canonical.fold(GameState(state.header)) { current, entry ->
                    checkDeadline(deadlineNanos)
                    current.step(TextCodec.parse(entry))
                }
            check(replayed == state) { "A generated game must replay to the identical state." }
            trace?.verified(state.header, canonical)
        }
        return SimulatedGame(
            configuration = configuration.id,
            seed = seed,
            steps = step,
            scores = state.publicView().scores,
            coverage = coverage?.snapshot() ?: GameCoverage.EMPTY,
            elapsedMillis = (System.nanoTime() - started) / 1_000_000,
        )
    }

    private fun checkDeadline(deadlineNanos: Long) {
        if (Thread.currentThread().isInterrupted || System.nanoTime() >= deadlineNanos) {
            throw CancellationException("The training run reached its deadline or was canceled.")
        }
    }

    private fun resolve(
        initial: GameState,
        random: Random,
        entries: MutableList<Entry>?,
        observer: ((GameState, Entry, GameTransition) -> Unit)?,
    ): GameState {
        var state = initial
        repeat(10000) {
            val need = (state.prompts().singleOrNull() as? Prompt.System)?.need ?: return state
            val outcome =
                when (need) {
                    is SystemNeed.Shuffle -> Entry.Shuffle(need.cards.shuffled(random))
                    is SystemNeed.Draw -> GameOutcome.Draw(need.player, need.reference, need.card)
                    is SystemNeed.GameRoll ->
                        GameOutcome.Roll(
                            need.kind,
                            List(need.diceCount) { DieRoll(random.nextInt(1, 7)) },
                            need.players,
                        )
                    is SystemNeed.Trade ->
                        GameOutcome.Trade(
                            need.owner,
                            need.recipient,
                            state
                                .playerState(need.owner)
                                .hand
                                .map(HandCard::reference)
                                .random(random),
                        )
                }
            entries?.add(outcome)
            state = step(state, outcome, observer)
        }
        error("A training authority sequence must reach a player decision.")
    }

    private fun step(
        before: GameState,
        entry: Entry,
        observer: ((GameState, Entry, GameTransition) -> Unit)?,
    ): GameState {
        if (observer == null) return before.step(entry)
        val result = before.transition(entry)
        observer(before, entry, result)
        return result.state
    }
}
