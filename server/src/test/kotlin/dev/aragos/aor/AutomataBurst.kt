package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode
import com.sun.management.ThreadMXBean
import io.ktor.server.engine.embeddedServer
import io.ktor.server.netty.Netty
import java.lang.management.ManagementFactory
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.time.Duration
import java.util.UUID
import kotlinx.coroutines.runBlocking

/** Run the same legal bot commands against old and new builds, with the Docker JVM budget. */
fun main(args: Array<String>) {
    val refreshIntervalMillis = args.single().toLong()
    require(refreshIntervalMillis >= 0) { "The refresh interval must be nonnegative." }
    PostgresFixture().use { fixture ->
        val service = fixture.service(BurstRandom)
        val created =
            service.create(
                names = listOf("Human"),
                bots = (2..3).map { AutomatedPlayerRequest("Automaton $it") },
            )
        val initial = fixture.store.read(created.gameId)
        val human = initial.header.creatorId
        val before =
            generateSequence(initial) { game ->
                    if (game.state().stage == Stage.FINISHED) null else play(service.driver, game)
                }
                .firstOrNull { it.state().playerState(human).misery == MiseryStep.CHAOS }
                ?: error("The human must enter Chaos before the game finishes.")
        val moves = buildList {
            var game = before
            while (game.state().stage != Stage.FINISHED) {
                val actor = nextActor(game)
                check(actor in game.bots) { "The burst must consist entirely of automated moves." }
                val command = burstCommand(game.state(), actor)
                add(BurstMove(actor, command))
                game = service.driver.submit(game, actor, command)
            }
        }
        check(before.revision >= 100 && moves.size >= 25) {
            "Expected a long save and sustained burst, got revision ${before.revision} and ${moves.size} moves."
        }
        fixture.store.update(before.id) { before }
        val token = created.links.single().path.substringAfter("token=")
        val server =
            embeddedServer(Netty, host = "127.0.0.1", port = 0) {
                    module(service, hosted = null)
                }
                .start()
        try {
            val port = runBlocking { server.engine.resolvedConnectors().single().port }
            runBurst(fixture, before, moves, token, port, refreshIntervalMillis)
        } finally {
            server.stop(100, 2000)
        }
    }
}

private data class BurstMove(val actor: PlayerId, val command: String)

private object BurstRandom : SetupRandom {
    override fun shuffle(cards: List<String>): List<String> = cards

    override fun roll(count: Int): List<DieRoll> = List(count) { DieRoll(it + 1) }
}

private fun nextActor(game: StoredGame): PlayerId =
    when (val prompt = game.state().prompts().single()) {
        is Prompt.SinglePlayer -> prompt.player
        is Prompt.MultiPlayer -> prompt.players.first { it !in game.pendingBids }
        is Prompt.System -> error("The authority must resolve outcomes before publishing a game.")
    }

private fun play(driver: GameDriver, game: StoredGame): StoredGame {
    val actor = nextActor(game)
    return driver.submit(game, actor, burstCommand(game.state(), actor))
}

private fun burstCommand(state: GameState, actor: PlayerId): String {
    val human = actor == state.header.creatorId
    val choices = state.legalChoices(actor).commands
    return when {
        state.stage == Stage.BIDDING -> "bid-capital ${7 - actor.value.removePrefix("p").toInt()}"
        state.stage == Stage.TOKEN_PURCHASE -> "buy-tokens 0"
        human && "stabilize misery" in choices -> "stabilize misery"
        "stabilize cash" in choices -> "stabilize cash"
        "stabilize misery" in choices -> "stabilize misery"
        human && "buy-card" in choices -> "buy-card"
        "pass" in choices -> "pass"
        else -> choices.firstOrNull() ?: error("Expected a command for $actor at ${state.stage}.")
    }
}

private fun runBurst(
    fixture: PostgresFixture,
    before: StoredGame,
    moves: List<BurstMove>,
    token: String,
    port: Int,
    refreshIntervalMillis: Long,
) {
    val client = HttpClient.newHttpClient()
    val runnerId = UUID.randomUUID().toString()
    val url = "http://127.0.0.1:$port/api/games/${before.id}"
    fun request(path: String, body: Map<String, Any?>? = null): JsonNode {
        val request =
            HttpRequest.newBuilder(URI.create("$url$path"))
                .timeout(Duration.ofSeconds(30))
                .header("Authorization", "Bearer $token")
        if (body != null) {
            request
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body)))
        }
        val response = client.send(request.build(), HttpResponse.BodyHandlers.ofString())
        check(response.statusCode() == 200) {
            "$path returned ${response.statusCode()}: ${response.body()}"
        }
        return json.readTree(response.body())
    }

    request("")
    val threads = ManagementFactory.getThreadMXBean() as ThreadMXBean
    val gc = ManagementFactory.getGarbageCollectorMXBeans()
    val startCollections = gc.sumOf { it.collectionCount.coerceAtLeast(0) }
    val allocated = threads.totalThreadAllocatedBytes
    val started = System.nanoTime()
    var refreshed = started - refreshIntervalMillis * 1_000_000
    var refreshes = 0
    var work =
        request(
            "/bots/runner",
            mapOf("operation" to "claim", "expectedEpoch" to 0, "runnerId" to runnerId),
        )
    for ((index, move) in moves.withIndex()) {
        val remainingLease = work.field("leaseUntil").asLong() - System.currentTimeMillis()
        if (remainingLease <= 10_000) {
            work =
                request(
                    "/bots/runner",
                    mapOf(
                        "operation" to "renew",
                        "expectedEpoch" to work.field("epoch"),
                        "runnerId" to runnerId,
                    ),
                )
        }
        val job = work.field("observations").single()
        check(job.field("seat").asText() == move.actor.value) { "Unexpected actor at move $index." }
        work =
            request(
                "/bots/commands",
                mapOf(
                    "runnerId" to runnerId,
                    "epoch" to work.field("epoch"),
                    "expectedRevision" to work.field("revision"),
                    "expectedSubmissionVersion" to job["submissionVersion"],
                    "operationId" to UUID.randomUUID().toString(),
                    "seat" to move.actor,
                    "decisionId" to job.field("decisionId"),
                    "command" to move.command,
                ),
            )
        if (
            work.field("observations").isEmpty ||
                System.nanoTime() - refreshed >= refreshIntervalMillis * 1_000_000
        ) {
            request("")
            refreshes++
            refreshed = System.nanoTime()
        }
    }
    val elapsed = Duration.ofNanos(System.nanoTime() - started)
    val bytes = threads.totalThreadAllocatedBytes - allocated
    val collections = gc.sumOf { it.collectionCount.coerceAtLeast(0) } - startCollections
    val final = request("")
    val recovered = fixture.reopened().get(before.id, token)
    check(recovered.game.stage == Stage.FINISHED) { "The completed game must reopen." }
    check(json.readTree(json.writeValueAsString(recovered)) == final) {
        "Fresh SQL replay must reproduce the final authorized snapshot."
    }
    println(
        "Automata burst: revisions ${before.revision}–${recovered.revision}, " +
            "${moves.size} commands, $refreshes snapshot refreshes, ${elapsed.toMillis()} ms, " +
            "$bytes allocated bytes, $collections GC collections"
    )
}
