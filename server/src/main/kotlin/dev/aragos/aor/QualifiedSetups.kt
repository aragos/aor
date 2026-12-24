package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode

/** A frozen list of publicly playable configurations from a controller's qualification study. */
internal class QualifiedSetups(
    resource: String,
    private val rebuildRule: RebuiltMarkerBonus = RebuiltMarkerBonus.EXCLUDE,
) {
    private data class Setup(val playerCount: Int, val rules: RuleOptions)

    private val setups =
        checkNotNull(javaClass.getResourceAsStream("/automata/$resource")) {
                "The qualification table $resource must be packaged with the server."
            }
            .use { input ->
                val rows = json.readTree(input).array().map(::parse)
                rows.toSet().also {
                    require(it.size == rows.size) { "Duplicate setups in $resource." }
                }
            }

    private fun parse(row: JsonNode): Setup {
        require(row.field("rebuiltMarkerBonus").string() == rebuildRule.commandValue) {
            "Expected the frozen ${rebuildRule.commandValue} event rebuild rule."
        }
        return Setup(
            playerCount = row.field("count").integer(),
            rules =
                RuleOptions(
                    deckModification = row.field("deckModification").boolean(),
                    initialCard =
                        InitialCardRule.entries.single {
                            it.commandValue == row.field("initialCard").string()
                        },
                    immediateMasterArtDiscard = row.field("immediateMasterArtDiscard").boolean(),
                    map = MapRule.entries.single { it.commandValue == row.field("map").string() },
                    drawThreeKeepTwo = row.field("drawThree").boolean(),
                ),
        )
    }

    fun includes(playerCount: Int, rules: RuleOptions): Boolean =
        Setup(playerCount, rules) in setups

    fun includes(state: GameState): Boolean = includes(state.header.players.size, state.rules)
}

/** A rollback switch changes assignment to new games only. */
internal fun newAssignmentsEnabled(variable: String): Boolean =
    when (System.getenv(variable)) {
        null,
        "true" -> true
        "false" -> false
        else -> error("$variable must be true or false.")
    }
