package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import java.nio.file.Files
import java.nio.file.Path

/** Replays an explicit operational upgrade under the current engine without fresh outcomes. */
internal fun replayUpgradedLog(
    header: JsonNode,
    entries: List<String>,
    phaseOutcomesDeferred: Boolean = false,
): GameState {
    val dataVersion = header.field("dataVersion").string()
    if (
        header.field("rulesVersion").string() !in setOf(RULES_VERSION, LEGACY_RULES_VERSION) ||
            CatalogVersion.entries.none { it.wireValue == dataVersion }
    ) {
        throw ServiceFailure(422, "HISTORY_IDENTITY_UNVERIFIABLE")
    }
    val currentHeader = header.gameHeader()
    try {
        if (entries.map(TextCodec::parse).map(Entry::toText) != entries) {
            throw ServiceFailure(422, "NONCANONICAL_LOG")
        }
        val state = replay(currentHeader, entries)
        if (phaseOutcomesDeferred) {
            require(state.stage.isTurnPhase && state.prompts().singleOrNull() is Prompt.System) {
                "A deferred phase log must end with an authority request."
            }
        } else {
            requireCompletedTransaction(state)
        }
        return state
    } catch (failure: ServiceFailure) {
        throw failure
    } catch (_: Exception) {
        throw ServiceFailure(422, "INVALID_GAME_LOG")
    }
}

/** Decodes the historical activation turns and catalog identity recorded with a game. */
internal fun JsonNode.gameHeader(): GameHeader =
    GameHeader(
        players =
            this.field("players").array().map { player ->
                Player(PlayerId(player.field("id").string()), player.field("name").string())
            },
        creatorId = PlayerId(this.field("creatorId").string()),
        rulesVersion = this.field("rulesVersion").string(),
        dataVersion = field("dataVersion").string(),
        drawRenaissanceFromTurn =
            this["drawRenaissanceFromTurn"]?.takeUnless(JsonNode::isNull)?.integer() ?: 1,
        darkCaravanFromTurn = this["darkCaravanFromTurn"]?.takeUnless(JsonNode::isNull)?.integer(),
        automaticChaosOrderFromTurn =
            this["automaticChaosOrderFromTurn"]?.takeUnless(JsonNode::isNull)?.integer(),
    )

/** Offline verification accepts one exported game or an export bundle; it writes nothing. */
fun main(args: Array<String>) {
    require(args.size == 1 && args[0].isNotBlank()) {
        "Provide an exported game or bundle JSON file."
    }
    val root = json.readTree(Files.readString(Path.of(args[0])))
    val logs = root["games"]?.array() ?: listOf(root)
    val results = logs.map { log ->
        val id = log.field("id").string()
        val result = runCatching {
            val boundary =
                log["revisions"]?.array()?.lastOrNull { revision ->
                    revision.field("entries").array().isNotEmpty() ||
                        revision["replaceFrom"]?.isNull == false
                }
            replayUpgradedLog(
                log.field("header"),
                log.field("entries").array().map(JsonNode::string),
                phaseOutcomesDeferred =
                    boundary?.let { it["defersPhaseOutcomes"] }?.boolean() == true,
            )
        }
        val description =
            result.fold(
                onSuccess = { "valid (${it.stage})" },
                onFailure = { "invalid (${(it as? ServiceFailure)?.code ?: "INVALID_GAME_LOG"})" },
            )
        println("$id: $description")
        result.isSuccess
    }
    check(results.all { it }) { "${results.count { !it }} of ${results.size} logs failed replay." }
    println("Verified ${results.size} game logs without changing storage.")
}
