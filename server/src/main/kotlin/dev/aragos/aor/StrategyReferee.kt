package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotObservations
import dev.aragos.aor.ai.hardAutomataVersion
import dev.aragos.aor.ai.hardCheckpointVersions
import java.util.Random

/** Private, offline authority. A cursor is the number of committed canonical engine entries. */
internal class StrategyTable(private val header: GameHeader, private val chanceSeed: Long) {
    private var state = GameState(header)
    private var cursor = 0
    private val recent = ArrayDeque<Pair<GameState, Entry>>()

    private val actors: List<PlayerId>
        get() =
            when (val prompt = state.prompts().singleOrNull()) {
                is Prompt.SinglePlayer -> listOf(prompt.player)
                is Prompt.MultiPlayer -> prompt.players
                else -> emptyList()
            }

    fun frame(): Map<String, Any?> =
        mapOf(
            "cursor" to cursor,
            "stage" to state.stage,
            "turn" to state.turnNumber,
            "epoch" to state.currentEpoch.number,
            "actors" to actors,
            "scores" to ScoreView.from(state),
        )

    private fun record(entry: Entry) {
        val after = state.step(entry)
        if (recent.size == 40) recent.removeFirst()
        recent.addLast(state to entry)
        state = after
        cursor++
    }

    private fun commit(actions: List<Entry.Action>): List<String> {
        val after = actions.fold(state, GameState::step)
        // A restarted continuation draws from the same stream at the same committed prefix.
        val random = Random(chanceSeed + cursor * -7046029254386353131L)
        val driver =
            GameDriver(
                object : SetupRandom {
                    override fun shuffle(cards: List<String>) = cards.shuffled(random)

                    override fun roll(count: Int) = List(count) { DieRoll(random.nextInt(6) + 1) }
                }
            )
        val (outcomes, _) = driver.resolveOutcomes(after)
        val entries = actions + outcomes
        entries.forEach(::record)
        return entries.map(Entry::toText)
    }

    /** Partial simultaneous answers are checked against the untouched pre-reveal position. */
    fun submit(commands: Map<PlayerId, String>): List<String> {
        val prompted = actors
        require(commands.isNotEmpty() && prompted.containsAll(commands.keys)) {
            "Every submitted command must belong to a seat prompted at this position."
        }
        val actions = prompted.mapNotNull { actor ->
            commands[actor]?.let { command -> TextCodec.parseAction(command, state, actor) }
        }
        if (actions.size == prompted.size) return commit(actions)
        actions.forEach(state::step)
        return emptyList()
    }

    /** Only this packet (and the seat's own saved plan) is passed to a playing agent. */
    fun position(seat: PlayerId, full: Boolean): Map<String, Any?> {
        require(seat in actors) { "Only a seat with a decision can request a playing position." }
        val decisionView = state.viewForDecision(seat)
        val view = if (full) state.viewForPlayer(seat) else decisionView.copy(catalog = null)
        val choices = state.legalChoices(seat)
        val decision =
            when (val prompt = state.prompts().single()) {
                is Prompt.SinglePlayer -> prompt.choice
                is Prompt.MultiPlayer -> prompt.choice
                is Prompt.System -> error("A seat can only answer a player decision.")
            }
        val observation =
            BotObservations.from(decisionView, choices, seat, decision, header.rulesVersion)
        val catalog =
            checkNotNull(decisionView.catalog) {
                "Reading a study board requires its public catalog."
            }
        return mapOf(
            "seat" to seat,
            "cursor" to cursor,
            "decision" to decision,
            "view" to view,
            "legalChoices" to choices,
            "suggestedCommands" to observation.candidates.map { it.command },
            "markets" to
                catalog.provinces
                    .filter { it.marketNumber > 1 }
                    .associate {
                        it.id to mapOf("size" to it.marketNumber, "commodities" to it.commodities)
                    },
            "recentHistory" to
                recent.map { (before, entry) -> HistoryProjection.line(before, entry, seat) },
        )
    }

    fun hard(seat: PlayerId, version: String?): BotDecisionWork {
        val checkpoint = version ?: hardAutomataVersion(header.players.size)
        require(checkpoint in hardCheckpointVersions) {
            "A study opponent needs a published Hard checkpoint."
        }
        val bot = AutomatedPlayer(BotDifficulty.HARD, checkpoint, 0)
        return bot.decisionWork(state, seat, "study/$cursor/$seat")
    }

    companion object {
        fun create(request: JsonNode): Pair<StrategyTable, List<String>> {
            val count = request.field("players").integer()
            require(count in 3..6) { "A study table requires three through six seats." }
            val players = (1..count).map { Player(PlayerId("p$it"), "Seat $it") }
            val header = GameHeader(players, players.first().id)
            val table = StrategyTable(header, request.field("seed").longInteger())
            val rules =
                request.field("options").properties().fold(RuleOptions()) { current, (key, node) ->
                    RuleOptionCommand(key, node.string()).resolve(current)
                }
            val opening =
                initialConfiguration(header.creatorId, rules) +
                    Entry.Action(header.creatorId, Command.Start)
            return table to table.commit(opening)
        }

        fun restore(request: JsonNode): StrategyTable {
            val table =
                StrategyTable(
                    request.field("header").gameHeader(),
                    request.field("seed").longInteger(),
                )
            request.field("entries").array().forEach { node ->
                val text = node.string()
                val entry = TextCodec.parse(text)
                require(entry.toText() == text) {
                    "A study prefix must contain canonical replay entries."
                }
                table.record(entry)
            }
            require(table.state.stage != Stage.CONFIGURATION) {
                "Select a position after setup has started."
            }
            requireCompletedTransaction(table.state)
            return table
        }
    }

    fun creation(entries: List<String>): Map<String, Any> =
        mapOf("header" to header, "entries" to entries, "frame" to frame())
}

/** One JSON request and response per line on a trusted coordinator pipe. */
object StrategyReferee {
    @JvmStatic
    fun main(args: Array<String>) {
        var current: StrategyTable? = null
        fun table() =
            checkNotNull(current) { "Create or restore a table before requesting a decision." }
        System.`in`.bufferedReader().forEachLine { line ->
            val response =
                try {
                    val request = json.readTree(line)
                    when (request.field("op").string()) {
                        "create" -> {
                            val (created, entries) = StrategyTable.create(request)
                            current = created
                            created.creation(entries)
                        }
                        "restore" -> StrategyTable.restore(request).also { current = it }.frame()
                        "view" ->
                            table()
                                .position(
                                    PlayerId(request.field("seat").string()),
                                    request["full"]?.boolean() ?: false,
                                )
                        "hard" ->
                            table()
                                .hard(
                                    PlayerId(request.field("seat").string()),
                                    request["version"]?.string(),
                                )
                        "submit" -> {
                            val commands =
                                request.field("commands").properties().associate { (key, value) ->
                                    PlayerId(key) to value.string()
                                }
                            val delta = table().submit(commands)
                            mapOf("entries" to delta, "frame" to table().frame())
                        }
                        else -> throw IllegalArgumentException("Unknown study referee operation.")
                    }
                } catch (failure: Exception) {
                    mapOf(
                        "error" to (failure.message ?: failure.javaClass.simpleName),
                        "diagnostic" to (failure as? DomainRejection)?.diagnostic,
                    )
                }
            println(json.writeValueAsString(response))
        }
    }
}
