package dev.aragos.aor

import com.fasterxml.jackson.databind.node.ObjectNode
import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import java.util.UUID
import kotlin.test.AfterTest
import kotlin.test.Test

class EventRebuildBonusMigrationTest {
    private val directory = Files.createTempDirectory("aor-event-rebuild-bonus-")
    private val store = FileGameStore(directory)
    private val migration = ExpansionRuleMigration.EVENT_REBUILD_BONUS
    private val driver = GameDriver(RebuildRandom)
    private val venice = PlayerId("p1")
    private val genoa = PlayerId("p2")
    private val barcelona = PlayerId("p3")

    @AfterTest
    fun clean() {
        directory.toFile().deleteRecursively()
    }

    @Test
    fun oldRebuildReplaysWithoutABonusAndTheNextRebuildEarnsOneAfterRestart() {
        val firstTurn = playTurn(opening())
        val source = driver.submit(firstTurn, venice, "buy-tokens 4")
        val original = writeLegacySave(source)

        val migrated = migration.run(store)
        val reopened = FileGameStore(directory)
        val upgraded = reopened.read(source.id)
        reopened.update(source.id, ::playTurn)
        val continued = FileGameStore(directory).read(source.id)
        val draws =
            HistoryProjection.forPlayer(continued, venice).events.filter {
                it.drawReason == CardDrawReason.EXPANSION_BONUS
            }

        assertThat(migrated).containsExactly(source.id)
        assertThat(upgraded.header.eventRebuildBonusFromTurn).isEqualTo(2)
        assertThat(upgraded.revisions.dropLast(1)).isEqualTo(source.revisions)
        assertThat(upgraded.pendingBids).isEqualTo(source.pendingBids)
        assertThat(upgraded.state()).isEqualTo(source.state().copy(header = upgraded.header))
        val archive =
            checkNotNull(upgraded.revisions.last().storageArchive) {
                "The expansion bonus upgrade must retain its exact predecessor."
            }
        assertThat(reopened.archivedDocument(source.id, archive)).isEqualTo(original)
        assertThat(draws.map { it.turnNumber to it.actor }).containsExactly(2 to venice)
    }

    @Test
    fun postgresUpgradeBeforeFirstExpansionActivatesImmediatelyAndOnlyOnce() =
        PostgresFixture().use { database ->
            val source = opening()
            database.store.create(source)
            val original = database.store.document(source.id)

            migration.run(database.store)
            val reopened = database.reopened().store as ManagedGameStore
            val repeated = migration.run(reopened)
            val upgraded = reopened.read(source.id)
            val continued = reopened.update(source.id, ::playTurn)

            assertThat(repeated).isEmpty()
            assertThat(upgraded.revision).isEqualTo(source.revision + 1)
            assertThat(upgraded.header.eventRebuildBonusFromTurn).isEqualTo(1)
            val archive =
                checkNotNull(upgraded.revisions.last().storageArchive) {
                    "The PostgreSQL checkpoint must retain the source game."
                }
            assertThat(reopened.archivedDocument(source.id, archive)).isEqualTo(original)
            assertThat(
                    HistoryProjection.forPlayer(continued, venice)
                        .events
                        .single { it.drawReason == CardDrawReason.EXPANSION_BONUS }
                        .actor
                )
                .isEqualTo(venice)
        }

    @Test
    fun rewoundExpansionKeepsItsOriginalRule() {
        val opening = opening()
        val played = playTurn(opening)
        val rewound = HistoryEdits.undo(played, venice, opening.state().entryCount)
        writeLegacySave(rewound)

        migration.run(store)
        val restored = FileGameStore(directory).read(rewound.id)

        assertThat(restored.header.eventRebuildBonusFromTurn).isEqualTo(2)
        assertThat(restored.state().rebuiltMarkerBonus).isEqualTo(RebuiltMarkerBonus.EXCLUDE)
        assertThat(restored.effectiveEntries()).isEqualTo(opening.effectiveEntries())
    }

    @Test
    fun abandonedGameKeepsItsOriginalRevision() {
        val closed = opening().copy(initialStatus = GameStatus.ABANDONED)
        val original = writeLegacySave(closed)

        val migrated = migration.run(store)

        assertThat(migrated).isEmpty()
        assertThat(store.document(closed.id)).isEqualTo(original)
    }

    private fun writeLegacySave(game: StoredGame): String {
        val raw = json.readTree(GameDocuments.write(game)) as ObjectNode
        (raw["header"] as ObjectNode).remove("eventRebuildBonusFromTurn")
        val original = json.writeValueAsString(raw)
        Files.writeString(directory.resolve("${game.id}.json"), original)
        return original
    }

    private fun opening(): StoredGame {
        val players = listOf(venice, genoa, barcelona).map { Player(it, it.value) }
        val initial =
            driver.create(
                UUID.randomUUID().toString(),
                GameHeader(players, venice, eventRebuildBonusFromTurn = null),
                players.associate { it.id to it.id.value.last().toString().padStart(64, '0') },
                undoPolicy = UndoPolicy.LINEAR_GAME,
            )
        return listOf(
                venice to "bid-capital 3",
                genoa to "bid-capital 2",
                barcelona to "bid-capital 1",
                venice to "choose-capital venice",
                genoa to "choose-capital genoa",
                barcelona to "choose-capital barcelona",
            )
            .fold(initial) { game, (actor, command) -> driver.submit(game, actor, command) }
    }

    /** Rebellion and then Pirates each reduce Venice, the only market rebuilt on either turn. */
    private fun playTurn(start: StoredGame): StoredGame {
        val turn = start.state().turnNumber
        val event = if (turn == 1) "rebellion" else "pirates-vikings"
        return generateSequence(start) { game ->
                val state = game.state()
                val prompt = game.readyPrompts(state).single()
                val actor = prompt.players.first()
                val player = state.playerState(actor)
                val card = player.hand.firstOrNull { it.definition.id == event }
                val command =
                    when {
                        state.stage == Stage.TOKEN_PURCHASE && actor == venice -> "buy-tokens 4"
                        state.stage == Stage.TOKEN_PURCHASE && actor == genoa -> "buy-tokens 0"
                        state.stage == Stage.TOKEN_PURCHASE -> "buy-tokens 1"
                        state.stage == Stage.PLAY_CARDS && card != null ->
                            "play ${card.reference} province venice"
                        prompt.choice == "purchase-stabilization" -> "stabilize cash"
                        state.stage == Stage.EXPANSION &&
                            actor == venice &&
                            player.poolTokens == 4 -> "place 4 venice"
                        else -> "pass"
                    }
                driver.submit(game, actor, command)
            }
            .take(50)
            .first { it.state().turnNumber != turn }
    }

    private object RebuildRandom : SetupRandom {
        override fun shuffle(cards: List<String>): List<String> {
            val events = listOf("rebellion", "pirates-vikings")
            return events + (cards - events)
        }

        override fun roll(count: Int): List<DieRoll> = List(count) { DieRoll(6) }
    }
}
