package dev.aragos.aor

import com.fasterxml.jackson.databind.node.ObjectNode
import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.BOT_POLICY_VERSION
import dev.aragos.aor.ai.STRATEGY_VERSION
import io.ktor.client.HttpClient
import io.ktor.client.request.bearerAuth
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsBytes
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import java.awt.image.BufferedImage
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.Path
import java.time.Instant
import java.util.Base64
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.zip.ZipInputStream
import javax.imageio.ImageIO
import kotlin.test.Test
import kotlin.test.assertFailsWith
import org.junit.Assume.assumeFalse
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

@RunWith(Parameterized::class)
class HostedApplicationTest(private val postgres: Boolean) {
    companion object {
        @JvmStatic
        @Parameterized.Parameters(name = "postgres={0}")
        fun backends(): List<Array<Any>> = listOf(arrayOf<Any>(false), arrayOf<Any>(true))
    }

    @Test
    fun signupRequiresVerifiedEmail() = withHosted {
        val response =
            post(
                "/api/players/register",
                "unverified",
                mapOf("handle" to "new-player"),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(accounts.find(AccountId("unverified"))).isNull()
    }

    @Test
    fun publicHandlesRemainUniqueAcrossServerRestarts() = withHosted {
        accounts.register(AccountId("new-user"), "New-Player")

        val response =
            post(
                "/api/players/register",
                "another-user",
                mapOf("handle" to "new-player"),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(reopenedAccounts().find(AccountId("new-user"))?.handle)
            .isEqualTo(PlayerHandle("New-Player"))
    }

    @Test
    fun registrationRequiresOnlyAUniqueHandle() = withHosted {
        val response = post("/api/players/register", "new-user", mapOf("handle" to "New-Player"))

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        val account = json.readTree(response.bodyAsText())
        assertThat(account["handle"].asText()).isEqualTo("New-Player")
        assertThat(account.has("displayName")).isFalse()
        assertThat(reopenedAccounts().find(AccountId("new-user")))
            .isEqualTo(RegisteredAccount(AccountId("new-user"), PlayerHandle("New-Player")))
    }

    @Test
    fun directorySearchIgnoresHandleCaseAfterRestart() = withHosted {
        accounts.register(AccountId("new-user"), "New-Player")

        val matches = reopenedAccounts().search("nEW-pLA")

        assertThat(matches.map { it.handle.value }).containsExactly("New-Player")
    }

    @Test
    fun registeredGamesUseHandlesForPlayerNames() = withHosted {
        val game = game()

        val response = client.get("/api/games/${game.gameId}") { bearerAuth("alice") }

        val players = json.readTree(response.bodyAsText())["game"]["players"]
        assertThat(players.map { it["name"].asText() }).containsExactly("@alice", "@bob", "@carol")
    }

    @Test
    fun administrativeListingsRetainLocalSeatNamesWithoutAccountMemberships() = withHosted {
        accounts.register(AccountId("null"), "literal-null")
        service.create(listOf("Local Alice", "Local Bob", "Local Carol"))

        val response = client.get("/api/admin/games?status=all") { bearerAuth("admin") }

        val players = json.readTree(response.bodyAsText())["games"][0]["players"]
        assertThat(players.map { it["name"].asText() })
            .containsExactly("Local Alice", "Local Bob", "Local Carol")
    }

    @Test
    fun existingGamesShowHandlesWithoutRewritingRecordedHistory() = withHosted {
        val players =
            listOf("alice", "bob", "carol").mapIndexed { index, account ->
                PlayerId("p${index + 1}") to account
            }
        val game =
            GameDriver(FixedRandom())
                .create(
                    UUID.randomUUID().toString(),
                    GameHeader(
                        players = players.map { (id, _) -> Player(id, "Former $id") },
                        creatorId = PlayerId("p1"),
                    ),
                    emptyMap(),
                )
                .copy(memberships = players.toMap())
        store.create(game)
        val storedBefore = store.document(game.id)
        val eventsBefore = service.get(game.id, GameAccess.Account(AccountId("alice"))).events

        val response = client.get("/api/games/${game.id}") { bearerAuth("alice") }
        val listing = client.get("/api/games?status=all") { bearerAuth("alice") }

        val snapshot = json.readTree(response.bodyAsText())
        assertThat(snapshot["game"]["players"].map { it["name"].asText() })
            .containsExactly("@alice", "@bob", "@carol")
        assertThat(
                json.readTree(listing.bodyAsText())["games"][0]["players"].map {
                    it["name"].asText()
                }
            )
            .containsExactly("@alice", "@bob", "@carol")
        assertThat(snapshot["events"]).isEqualTo(json.valueToTree(eventsBefore))
        assertThat(store.document(game.id)).isEqualTo(storedBefore)
    }

    @Test
    fun nonApprovedPlayersCannotCreateGames() = withHosted {
        val response =
            post("/api/games", "bob", mapOf("players" to listOf("bob", "alice", "carol")))

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun adminApprovalAllowsARegisteredPlayerToCreateGames() = withHosted {
        post("/api/admin/players/bob/creation", "admin", mapOf("allowed" to true))

        val response =
            post("/api/games", "bob", mapOf("players" to listOf("bob", "alice", "carol")))

        assertThat(response.status).isEqualTo(HttpStatusCode.Created)
        assertThat(json.readTree(response.bodyAsText())["registered"].asBoolean()).isTrue()
    }

    @Test
    fun onlineCreationRejectsUnsupportedDifficultyWithoutSavingAGame() = withHosted {
        val response =
            post(
                "/api/games",
                "alice",
                mapOf(
                    "players" to listOf("alice", "bob"),
                    "bots" to listOf(mapOf("difficulty" to "EASY")),
                ),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("INVALID_BOT_DIFFICULTY")
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun onlineCreationRequiresAtLeastThreeHumanPlayers() = withHosted {
        val response = post("/api/games", "alice", mapOf("players" to listOf("alice", "bob")))

        assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun onlineCreationAcceptsAnEmptyLegacyBotSelection() = withHosted {
        val response =
            post(
                "/api/games",
                "alice",
                mapOf("players" to listOf("alice", "bob", "carol"), "bots" to emptyList<Any>()),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.Created)
        val stored = store.read(json.readTree(response.bodyAsText())["gameId"].asText())
        assertThat(stored.memberships.values).containsExactly("alice", "bob", "carol")
        assertThat(stored.bots).isEmpty()
    }

    @Test
    fun legacyHumanOnlySaveCanCheckpointAndContinueWithoutAutomationFields() = withHosted {
        val created = game()
        val legacy = json.readTree(store.document(created.gameId)) as ObjectNode
        legacy.remove(listOf("bots", "botRunner"))
        replaceDocument(created.gameId, legacy)
        val state = store.read(created.gameId).state()

        val upgraded =
            hosted.administration.replaceLog(
                created.gameId,
                AccountId("admin"),
                2,
                hosted.administration.log(created.gameId).entries,
            )
        val continued = command(created.gameId, "alice", upgraded.revision, "bid-capital 12")

        assertThat(continued.status).isEqualTo(HttpStatusCode.OK)
        assertThat(store.read(created.gameId).state()).isEqualTo(state)
        assertThat(store.read(created.gameId).pendingBids[PlayerId("p1")]).isEqualTo(12)
        assertThat(store.read(created.gameId).bots).isEmpty()
    }

    @Test
    fun onlineGameAcceptsTheCreatorsBrowserDecisionForTheVersionedSeat() = withHosted {
        val created =
            post(
                "/api/games",
                "alice",
                mapOf(
                    "players" to listOf("alice", "bob"),
                    "bots" to listOf(emptyMap<String, String>()),
                ),
            )
        assertThat(created.status).isEqualTo(HttpStatusCode.Created)
        val gameId = json.readTree(created.bodyAsText())["gameId"].asText()
        val runnerId = UUID.randomUUID().toString()
        val claimed =
            post(
                "/api/games/$gameId/bots/runner",
                "alice",
                mapOf("operation" to "claim", "runnerId" to runnerId, "expectedEpoch" to 0),
            )
        val work = json.readTree(claimed.bodyAsText())
        val job = work["observations"].single()
        val operationId = UUID.randomUUID().toString()
        val request =
            mapOf(
                "expectedRevision" to work["revision"].asInt(),
                "expectedSubmissionVersion" to null,
                "runnerId" to runnerId,
                "epoch" to work["epoch"].asInt(),
                "operationId" to operationId,
                "seat" to job["seat"].asText(),
                "decisionId" to job["decisionId"].asText(),
            )

        val rejected = post("/api/games/$gameId/bots/commands", "alice", request)
        val submission = request + ("command" to "bid-capital 10")
        val accepted = post("/api/games/$gameId/bots/commands", "alice", submission)
        val retried = post("/api/games/$gameId/bots/commands", "alice", submission)
        val stored = store.read(gameId)

        assertThat(job["policyVersion"].asText()).isEqualTo(STRATEGY_VERSION)
        assertThat(job["observation"]["playerId"].asText()).isEqualTo("p3")
        assertThat(job["seed"].isInt).isTrue()
        assertThat(rejected.status).isEqualTo(HttpStatusCode.BadRequest)
        assertThat(accepted.status).isEqualTo(HttpStatusCode.OK)
        assertThat(retried.status).isEqualTo(HttpStatusCode.OK)
        assertThat(stored.memberships.keys).containsExactly(PlayerId("p1"), PlayerId("p2"))
        assertThat(stored.bots.values.single().policyVersion).isEqualTo(STRATEGY_VERSION)
        assertThat(stored.pendingBids.keys).containsExactly(PlayerId("p3"))
        assertThat(stored.revision).isEqualTo(work["revision"].asInt())
        assertThat(json.readTree(accepted.bodyAsText())["operationReceipts"].single().asText())
            .isEqualTo(operationId)
    }

    private val soloRequest =
        mapOf<String, Any>(
            "players" to listOf("alice"),
            "bots" to List(2) { emptyMap<String, String>() },
        )

    @Test
    fun playtestEligibilityDependsOnTheExactSetup() = withHosted {
        val path = "/api/playtests/eligibility"
        val standard = post(path, "alice", mapOf("players" to 3))
        val european =
            post(path, "alice", mapOf("players" to 3, "options" to mapOf("map" to "european")))

        assertThat(json.readTree(standard.bodyAsText()).field("eligible").boolean()).isTrue()
        assertThat(json.readTree(european.bodyAsText()).field("eligible").boolean()).isFalse()
    }

    @Test
    fun eligibleSoloGameRequiresExplicitPlaytestConsent() = withHosted {
        val response = post("/api/games", "alice", soloRequest)

        val id = json.readTree(response.bodyAsText()).field("gameId").string()
        assertThat(store.read(id).playtest).isNull()
    }

    @Test
    fun consentEnrollsTheCreatorWithoutRevealingTheAssignedVersion() = withHosted {
        val response = post("/api/games", "alice", soloRequest + ("playtest" to true))
        val id = json.readTree(response.bodyAsText()).field("gameId").string()
        val view = json.readTree(get("/api/games/$id", "alice").bodyAsText())

        assertThat(store.read(id).playtest).isNotNull()
        assertThat(view.field("playtest").field("version").isNull).isTrue()
        assertThat(view["automation"]["players"].map { it["policyVersion"].asText() })
            .containsExactly("hard", "hard")
    }

    @Test
    fun playtestCreationRejectsAnUnqualifiedConfiguration() = withHosted {
        val request =
            soloRequest + mapOf("playtest" to true, "options" to mapOf("map" to "european"))

        val response = post("/api/games", "alice", request)

        assertThat(response.status).isEqualTo(HttpStatusCode.UnprocessableEntity)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("PLAYTEST_UNAVAILABLE")
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun aCreatorCannotEnrollAnotherHumanInAPlaytest() = withHosted {
        val request = soloRequest + mapOf("playtest" to true, "players" to listOf("alice", "bob"))

        val response = post("/api/games", "alice", request)

        assertThat(response.status).isEqualTo(HttpStatusCode.UnprocessableEntity)
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun latestPlaytestUsesCreationTimeEvenWhenBothGamesAreUnfinished() = withHosted {
        val latest = store.update(automatedGame(playtest = true).gameId) { it.copy(createdAt = 10) }
        val earlier = store.update(automatedGame(playtest = true).gameId) { it.copy(createdAt = 9) }
        val unrelated = game().gameId
        val document = json.readTree(store.document(unrelated)) as ObjectNode
        document.remove("header")
        replaceDocument(unrelated, document)

        val version = store.withPlaytestAssignment(AccountId("alice")) { it }

        assertThat(version).isNotNull()
        assertThat(version).isEqualTo(latest.playtest?.version)
        assertThat(version).isNotEqualTo(earlier.playtest?.version)
    }

    @Test
    fun latestPlaytestBreaksTiedCreationTimesByDescendingGameId() = withHosted {
        val games =
            List(2) {
                store.update(automatedGame(playtest = true).gameId) { game ->
                    game.copy(createdAt = 1)
                }
            }

        val version = store.withPlaytestAssignment(AccountId("alice")) { it }

        assertThat(version).isEqualTo(games.maxBy(StoredGame::id).playtest?.version)
    }

    @Test
    fun latestPlaytestIgnoresOtherAccounts() = withHosted {
        automatedGame(playtest = true)
        game()

        val version = store.withPlaytestAssignment(AccountId("bob")) { it }

        assertThat(version).isNull()
    }

    @Test
    fun simultaneousPlaytestsForOneAccountReceiveDifferentVersions() = withHosted {
        automatedGame(playtest = true)
        val start = CountDownLatch(1)
        val pool = Executors.newFixedThreadPool(2)
        val versions =
            try {
                val requests =
                    List(2) {
                        pool.submit<CreatedGame> {
                            start.await()
                            automatedGame(playtest = true)
                        }
                    }
                start.countDown()
                requests.map { store.read(it.get().gameId).playtest?.version }
            } finally {
                pool.shutdownNow()
            }

        assertThat(versions).containsExactly(PlaytestVersion.INCUMBENT, PlaytestVersion.IMPROVED)
    }

    @Test
    fun aPlaytestCannotBeRatedBeforeTheGameEnds() = withHosted {
        val game = store.read(automatedGame(playtest = true).gameId)

        val response = post("/api/games/${game.id}/playtest", "alice", rating(game))

        assertThat(response.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("PLAYTEST_UNAVAILABLE")
        assertThat(store.read(game.id).playtest?.response).isNull()
    }

    @Test
    fun anAbandonedPlaytestAcceptsFeedbackAndRefreshesTheCreatorsVersion() = withHosted {
        val game = abandonedPlaytest()
        val path = "/api/games/${game.id}"
        val before = get(path, "alice")
        val answer = rating(game)

        val response = post("$path/playtest", "alice", answer)
        val after =
            client.get(path) {
                bearerAuth("alice")
                header(HttpHeaders.IfNoneMatch, before.headers[HttpHeaders.ETag])
            }
        val saved = GameDocuments.read(game.id, store.document(game.id))

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        assertThat(saved.playtest?.response).isEqualTo(answer)
        assertThat(saved.revisions).isEqualTo(game.revisions)
        assertThat(after.status).isEqualTo(HttpStatusCode.OK)
        assertThat(after.headers[HttpHeaders.ETag]).isNotEqualTo(before.headers[HttpHeaders.ETag])
        assertThat(json.readTree(after.bodyAsText())["playtest"]["version"].asText())
            .isEqualTo(game.playtest?.version?.name)
    }

    @Test
    fun spectatorAndAdministratorViewsStayPrivateAndUnchangedAfterFeedback() = withHosted {
        val game = abandonedPlaytest()
        val path = "/api/games/${game.id}"
        val before = client.get(path)
        val answer = rating(game)

        val submitted = post("$path/playtest", "alice", answer)
        val views = listOf(client.get(path), get(path, "outsider"), get(path, "admin"))

        assertThat(submitted.status).isEqualTo(HttpStatusCode.OK)
        for (view in views) {
            val body = view.bodyAsText()
            val snapshot = json.readTree(body)
            assertThat(view.status).isEqualTo(HttpStatusCode.OK)
            assertThat(view.headers[HttpHeaders.ETag]).isEqualTo(before.headers[HttpHeaders.ETag])
            assertThat(snapshot.hasNonNull("playtest")).isFalse()
            assertThat(snapshot["automation"]["players"].map { it["policyVersion"].asText() })
                .containsExactly("hard", "hard")
            assertThat(body).doesNotContain(PLAYTEST_COMMENT)
        }
    }

    @Test
    fun anAdministratorCannotAnswerTheParticipantsSurvey() = withHosted {
        val game = abandonedPlaytest()

        val response = post("/api/games/${game.id}/playtest", "admin", rating(game))

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(store.read(game.id).playtest?.response).isNull()
    }

    @Test
    fun aStaleSurveyCannotRateADifferentRevision() = withHosted {
        val game = abandonedPlaytest()
        val stale = rating(game).copy(revision = game.revision - 1)

        val response = post("/api/games/${game.id}/playtest", "alice", stale)

        assertThat(response.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("STALE_REVISION")
        assertThat(store.read(game.id).playtest?.response).isNull()
    }

    @Test
    fun aConflictingSurveyCannotReplaceTheFirstAnswer() = withHosted {
        val game = ratedPlaytest()

        val response =
            post("/api/games/${game.id}/playtest", "alice", rating(game).copy(difficulty = 1))

        assertThat(response.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(store.read(game.id).playtest?.response).isEqualTo(rating(game))
    }

    @Test
    fun repeatedSkipRevealsTheSameVersionWithoutSavingARating() = withHosted {
        val game = abandonedPlaytest()
        val skip = mapOf("revision" to game.revision, "skip" to true)
        val path = "/api/games/${game.id}/playtest"
        val first = post(path, "alice", skip)

        val retry = post(path, "alice", skip)

        assertThat(retry.status).isEqualTo(HttpStatusCode.OK)
        assertThat(retry.bodyAsText()).isEqualTo(first.bodyAsText())
        assertThat(json.readTree(retry.bodyAsText())["version"].asText())
            .isEqualTo(game.playtest?.version?.name)
        assertThat(store.read(game.id).playtest?.response)
            .isEqualTo(
                PlaytestResponse(game.revision, skip = true, difficulty = null, comment = null)
            )
    }

    @Test
    fun withdrawingConsentPreservesOpponentsAndGameHistory() = withHosted {
        val game = store.read(automatedGame(playtest = true).gameId)
        val path = "/api/games/${game.id}/playtest/withdraw"

        val response = post(path, "alice", emptyMap<String, String>())

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        assertThat(GameDocuments.read(game.id, store.document(game.id)))
            .isEqualTo(game.copy(playtest = null))
    }

    @Test
    fun aSpectatorCannotWithdrawSomeoneElsesPlaytest() = withHosted {
        val game = store.read(automatedGame(playtest = true).gameId)

        val response =
            post("/api/games/${game.id}/playtest/withdraw", "outsider", emptyMap<String, String>())

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(store.read(game.id).playtest).isEqualTo(game.playtest)
    }

    @Test
    fun aRematchRequiresASurveyAnswerOrSkip() = withHosted {
        val game = abandonedPlaytest()

        val response =
            post("/api/games/${game.id}/playtest/rematch", "alice", emptyMap<String, String>())

        assertThat(response.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(store.ids()).containsExactly(game.id)
    }

    @Test
    fun aRematchRechecksTheCreatorsCurrentPermission() = withHosted {
        val game = ratedPlaytest()
        accounts.allowCreation(AccountId("alice"), false)

        val response =
            post("/api/games/${game.id}/playtest/rematch", "alice", emptyMap<String, String>())

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("GAME_CREATION_FORBIDDEN")
        assertThat(store.ids()).containsExactly(game.id)
    }

    @Test
    fun anAdministratorCannotStartTheParticipantsRematch() = withHosted {
        val game = ratedPlaytest()

        val response =
            post("/api/games/${game.id}/playtest/rematch", "admin", emptyMap<String, String>())

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("GAME_MEMBERSHIP_REQUIRED")
        assertThat(store.ids()).containsExactly(game.id)
    }

    @Test
    fun retryingARematchReturnsOneFreshGameWithTheOtherVersion() = withHosted {
        val game = ratedPlaytest()
        val path = "/api/games/${game.id}/playtest/rematch"
        val first = post(path, "alice", emptyMap<String, String>())

        val retry = post(path, "alice", emptyMap<String, String>())
        val next = store.read(json.readTree(retry.bodyAsText()).field("gameId").string())

        assertThat(retry.status).isEqualTo(HttpStatusCode.OK)
        assertThat(retry.bodyAsText()).isEqualTo(first.bodyAsText())
        assertThat(store.ids()).containsExactly(game.id, next.id)
        assertThat(next.memberships).isEqualTo(game.memberships)
        assertThat(next.status).isEqualTo(GameStatus.ACTIVE)
        assertThat(next.playtest?.rematchOf).isEqualTo(UUID.fromString(game.id))
        assertThat(next.playtest?.version).isEqualTo(game.playtest?.version?.opposite())
        assertThat(next.playtest?.response).isNull()
        assertThat(next.bots.values.map(AutomatedPlayer::policyVersion))
            .containsNoneIn(game.bots.values.map(AutomatedPlayer::policyVersion))
    }

    @Test
    fun existingAutomatedGameCanContinueWithAnAcceptedSealedDecision() = withHosted {
        val gameId = existingAutomatedGame().gameId
        val runnerId = UUID.randomUUID().toString()
        val claimed =
            post(
                "/api/games/$gameId/bots/runner",
                "alice",
                mapOf("operation" to "claim", "runnerId" to runnerId, "expectedEpoch" to 0),
            )
        val work = json.readTree(claimed.bodyAsText())
        val job = work["observations"].first()
        val operationId = UUID.randomUUID().toString()

        val accepted =
            post(
                "/api/games/$gameId/bots/commands",
                "alice",
                mapOf(
                    "expectedRevision" to work["revision"].asInt(),
                    "expectedSubmissionVersion" to null,
                    "runnerId" to runnerId,
                    "epoch" to work["epoch"].asInt(),
                    "operationId" to operationId,
                    "seat" to job["seat"].asText(),
                    "decisionId" to job["decisionId"].asText(),
                    "command" to "bid-capital 10",
                ),
            )
        val result = json.readTree(accepted.bodyAsText())

        assertThat(accepted.status).isEqualTo(HttpStatusCode.OK)
        assertThat(result["revision"].asInt()).isEqualTo(work["revision"].asInt())
        assertThat(result["operationReceipts"].map { it.asText() }).contains(operationId)
        assertThat(result["observations"].size()).isEqualTo(1)
    }

    @Test
    fun agreementWritesRequireSeatMembership() = withHosted {
        val gameId = game().gameId

        val rejected =
            post(
                "/api/games/$gameId/agreements",
                "outsider",
                mapOf(
                    "operation" to "PREFERENCE",
                    "expectedRevision" to 2,
                    "operationId" to UUID.randomUUID().toString(),
                    "alwaysDecline" to true,
                ),
            )

        assertThat(rejected.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(store.read(gameId).agreements.alwaysDecline).isEmpty()
    }

    @Test
    fun spectatorsSeeBothPayoutsWhenTheSenderAcceptsAnOffTurnBotCounteroffer() = withHosted {
        val id = existingAutomatedGame().gameId
        val ready =
            store.update(id) { game ->
                listOf(
                        "p1" to "bid-capital 3",
                        "p2" to "bid-capital 2",
                        "p3" to "bid-capital 1",
                        "p1" to "choose-capital venice",
                        "p2" to "choose-capital genoa",
                        "p3" to "choose-capital barcelona",
                        "p1" to "buy-tokens 0",
                        "p2" to "buy-tokens 1",
                        "p3" to "buy-tokens 2",
                    )
                    .fold(game) { current, (seat, command) ->
                        service.driver.submit(current, PlayerId(seat), command)
                    }
            }
        val offerId = UUID.randomUUID()
        post(
            "/api/games/$id/agreements",
            "alice",
            mapOf(
                "expectedRevision" to ready.revision,
                "operationId" to offerId,
                "operation" to "PROPOSE_PAYOUT",
                "target" to "p2",
                "size" to "LOW",
            ),
        )
        val runner = UUID.randomUUID()
        val claimed =
            post(
                "/api/games/$id/bots/runner",
                "alice",
                mapOf("operation" to "claim", "runnerId" to runner),
            )
        val work = json.readTree(claimed.bodyAsText())

        val counter =
            post(
                "/api/games/$id/bots/agreements",
                "alice",
                mapOf(
                    "runnerId" to runner,
                    "epoch" to work.field("epoch").integer(),
                    "seat" to "p2",
                    "operation" to "COUNTER",
                    "size" to "HIGH",
                    "offerId" to offerId,
                    "operationId" to UUID.randomUUID(),
                    "expectedRevision" to ready.revision,
                    "expectedAgreementVersion" to work.field("agreementVersion").integer(),
                ),
            )
        val accepted =
            post(
                "/api/games/$id/agreements",
                "alice",
                mapOf(
                    "operation" to "ACCEPT",
                    "offerId" to offerId,
                    "operationId" to UUID.randomUUID(),
                    "expectedRevision" to ready.revision,
                ),
            )
        val spectator = json.readTree(client.get("/api/games/$id").bodyAsText())
        val offer = spectator.field("agreements").field("offers").single()

        assertThat(counter.status).isEqualTo(HttpStatusCode.OK)
        assertThat(accepted.status).isEqualTo(HttpStatusCode.OK)
        assertThat(spectator.field("revision").integer()).isEqualTo(ready.revision)
        assertThat(offer.field("signatories").map { it.string() }).containsExactly("p1", "p2")
        assertThat(offer.field("size").string()).isEqualTo("LOW")
        assertThat(offer.field("returnSize").string()).isEqualTo("HIGH")
        assertThat(offer.field("responses").map { it.field("operation").string() })
            .containsExactly("COUNTER", "ACCEPT")
            .inOrder()
        assertThat(offer.field("agreed").boolean()).isTrue()
    }

    @Test
    fun botAgreementWritesRequireTheCurrentLease() = withHosted {
        val id = existingAutomatedGame().gameId
        val runner = UUID.randomUUID()
        val claim =
            post(
                "/api/games/$id/bots/runner",
                "alice",
                mapOf("operation" to "claim", "runnerId" to runner),
            )
        val work = json.readTree(claim.bodyAsText())

        val rejected =
            post(
                "/api/games/$id/bots/agreements",
                "alice",
                mapOf(
                    "runnerId" to runner,
                    "epoch" to work.field("epoch").integer() - 1,
                    "seat" to "p2",
                    "operation" to "PROPOSE_ATTACK",
                    "target" to "p1",
                    "allies" to 1,
                    "expectedRevision" to work.field("revision").integer(),
                    "expectedAgreementVersion" to 0,
                    "operationId" to UUID.randomUUID(),
                ),
            )

        assertThat(rejected.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(json.readTree(rejected.bodyAsText()).field("code").string())
            .isEqualTo("BOT_STALE_EPOCH")
        assertThat(store.read(id).agreements.offers).isEmpty()
    }

    @Test
    fun authenticatedSpectatorsCannotAcquireBotWork() = withHosted {
        val gameId = existingAutomatedGame().gameId

        val rejected =
            post(
                "/api/games/$gameId/bots/runner",
                "outsider",
                mapOf("operation" to "claim", "runnerId" to UUID.randomUUID().toString()),
            )

        assertThat(rejected.status).isEqualTo(HttpStatusCode.Forbidden)
        assertThat(store.read(gameId).botRunner?.runnerId).isNull()
    }

    @Test
    fun newGamesRejectUnregisteredParticipants() = withHosted {
        val response =
            post("/api/games", "alice", mapOf("players" to listOf("alice", "bob", "unknown")))

        assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun creatorChosenGameNameAppearsInCreationSnapshotsAndTheDirectory() = withHosted {
        val response =
            post(
                "/api/games",
                "alice",
                mapOf(
                    "name" to "  Friday Renaissance  ",
                    "players" to listOf("alice", "bob", "carol"),
                ),
            )
        val created = json.readTree(response.bodyAsText())
        val snapshot =
            json.readTree(get("/api/games/${created["gameId"].asText()}", "bob").bodyAsText())
        val directory = json.readTree(get("/api/games", "alice").bodyAsText())

        assertThat(response.status).isEqualTo(HttpStatusCode.Created)
        assertThat(created["name"].asText()).isEqualTo("Friday Renaissance")
        assertThat(snapshot["name"].asText()).isEqualTo("Friday Renaissance")
        assertThat(directory["games"].single()["name"].asText()).isEqualTo("Friday Renaissance")
    }

    @Test
    fun creationRejectsAnEmptyGameNameWithoutSavingAGame() = withHosted {
        val response =
            post(
                "/api/games",
                "alice",
                mapOf("name" to "   ", "players" to listOf("alice", "bob", "carol")),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("INVALID_GAME_NAME")
        assertThat(store.ids()).isEmpty()
    }

    @Test
    fun creatorRoleDoesNotDependOnSeatOrder() = withHosted {
        val response =
            post("/api/games", "alice", mapOf("players" to listOf("bob", "alice", "carol")))
        val result = json.readTree(response.bodyAsText())
        val snapshot = get("/api/games/${result["gameId"].asText()}", "alice")
        val view = json.readTree(snapshot.bodyAsText())

        assertThat(view["creatorId"].asText()).isEqualTo("p2")
        assertThat(view["viewerId"].asText()).isEqualTo("p2")
        assertThat(result["links"].toString()).doesNotContain("token=")
    }

    @Test
    fun administratorRoleDoesNotGrantAnotherPlayersPrivateView() = withHosted {
        val game = game()

        val response = get("/api/games/${game.gameId}", "admin")

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        val snapshot = json.readTree(response.bodyAsText())
        assertThat(snapshot["viewerId"].isNull).isTrue()
        assertThat(snapshot["game"]["hand"].toList()).isEmpty()
        assertThat(snapshot["legalChoices"]["commands"].toList()).isEmpty()
    }

    @Test
    fun registeredDirectorySearchIdentifiesPlayersWithoutEmailAddresses() = withHosted {
        val response = get("/api/players?q=ali", "bob")
        val result = json.readTree(response.bodyAsText())

        assertThat(result.map { it["id"].asText() }).containsExactly("alice")
        assertThat(result[0]["handle"].asText()).isEqualTo("alice")
        assertThat(result[0].has("email")).isFalse()
    }

    @Test
    fun gameListUsesMembershipAndReadinessFilters() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 5")

        val alice = json.readTree(get("/api/games?status=my-move", "alice").bodyAsText())
        val bob = json.readTree(get("/api/games?status=my-move", "bob").bodyAsText())
        val outsider = json.readTree(get("/api/games?status=all", "outsider").bodyAsText())

        assertThat(alice["games"].size()).isEqualTo(0)
        assertThat(bob["games"][0]["id"].asText()).isEqualTo(game.gameId)
        assertThat(bob["games"][0]["status"].asText()).isEqualTo("MY_MOVE")
        assertThat(outsider["games"].size()).isEqualTo(0)
    }

    @Test
    fun otherGamesAreListedSeparatelyBeforePagination() = withHosted {
        val first = game()
        val second = game()
        val own =
            hosted.create(
                AccountIdentity(AccountId("alice"), true),
                listOf("alice", "bob", "outsider"),
                RuleOptions(),
                UndoPolicy.REGULAR_TURN,
            )
        val firstPage =
            json.readTree(get("/api/games?scope=other&status=all&limit=1", "outsider").bodyAsText())
        val cursor = firstPage["nextCursor"].asText()
        val secondPage =
            json.readTree(
                get("/api/games?scope=other&status=all&limit=1&after=$cursor", "outsider")
                    .bodyAsText()
            )
        val ownPage = json.readTree(get("/api/games?status=all", "outsider").bodyAsText())

        assertThat((firstPage["games"] + secondPage["games"]).map { it["id"].asText() })
            .containsExactly(first.gameId, second.gameId)
        assertThat(secondPage["nextCursor"].isNull).isTrue()
        assertThat(ownPage["games"].map { it["id"].asText() }).containsExactly(own.gameId)
        assertThat(firstPage["games"].single()["myMove"].asBoolean()).isFalse()
    }

    @Test
    fun otherGamesKeepPublicReadinessWithoutPrivateBidAmounts() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 17")

        val page =
            json.readTree(get("/api/games?scope=other&status=ongoing", "outsider").bodyAsText())

        val summary = page["games"].single()
        assertThat(summary["id"].asText()).isEqualTo(game.gameId)
        assertThat(summary["status"].asText()).isEqualTo("ONGOING")
        assertThat(summary["actionPlayers"].map { it.asText() }).containsExactly("p2", "p3")
        assertThat(summary.has("pendingBids")).isFalse()
    }

    @Test
    fun listingRejectsAnUnrecognizedMembershipScope() = withHosted {
        val response = get("/api/games?scope=all", "outsider")

        assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
    }

    @Test
    fun spectatorSnapshotsHidePrivateCardsBidsAndActionCapabilities() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 17")

        val response = get("/api/games/${game.gameId}", "outsider")

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        val snapshot = json.readTree(response.bodyAsText())
        assertThat(snapshot["viewerId"].isNull).isTrue()
        assertThat(snapshot["accountId"].isNull).isTrue()
        assertThat(snapshot["pendingBid"].isNull).isTrue()
        assertThat(snapshot["submissionVersion"].isNull).isTrue()
        assertThat(snapshot["submissionReceipts"].toList()).isEmpty()
        assertThat(snapshot["game"]["hand"].toList()).isEmpty()
        assertThat(snapshot["legalChoices"]["commands"].toList()).isEmpty()
        assertThat(snapshot["undo"]["available"].asBoolean()).isFalse()
        assertThat(snapshot["undo"]["actions"].toList()).isEmpty()
        assertThat(snapshot["submitted"].map { it.asText() }).containsExactly("p1")
        assertThat(
                snapshot["events"]
                    .filter { it["kind"].asText() == "DRAW_CARD" }
                    .map { it["card"].isNull }
            )
            .containsExactly(true, true, true)
        assertThat(
                snapshot["history"]
                    .filter { it.asText().startsWith("!draw ") }
                    .map { it.asText().substringAfterLast(' ') }
            )
            .containsExactly("<hidden>", "<hidden>", "<hidden>")
    }

    @Test
    fun spectatorAdministrativeHistoryDoesNotExposeAccountIdentifiers() = withHosted {
        val game = game()
        post(
            "/api/admin/games/${game.gameId}/status",
            "admin",
            mapOf(
                "expectedRevision" to 2,
                "action" to "cancel",
            ),
        )

        val snapshot = json.readTree(get("/api/games/${game.gameId}", "outsider").bodyAsText())

        assertThat(snapshot["history"].toString()).contains("by administrator")
        assertThat(snapshot["history"].toString()).doesNotContain("admin:admin")
    }

    @Test
    fun spectatorHistoricalSnapshotsRetainPublicOnlyProjection() = withHosted {
        val game = game()

        val response = get("/api/games/${game.gameId}/revisions/2", "outsider")

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        val snapshot = json.readTree(response.bodyAsText())
        assertThat(snapshot["viewerId"].isNull).isTrue()
        assertThat(snapshot["game"]["hand"].toList()).isEmpty()
        assertThat(
                snapshot["events"]
                    .filter { it["kind"].asText() == "DRAW_CARD" }
                    .map { it["card"].isNull }
            )
            .containsExactly(true, true, true)
    }

    @Test
    fun guestReadsMatchSpectatorProjectionAndKeepSeatValidatorsSeparate() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 17")
        val path = "/api/games/${game.gameId}"

        val guest = client.get(path)
        val member = get(path, "alice")
        val guestWithMemberValidator =
            client.get(path) {
                header(
                    HttpHeaders.IfNoneMatch,
                    checkNotNull(member.headers[HttpHeaders.ETag]) {
                        "A member snapshot should have an ETag."
                    },
                )
            }

        assertThat(guest.status).isEqualTo(HttpStatusCode.OK)
        assertThat(guest.bodyAsText()).isEqualTo(get(path, "outsider").bodyAsText())
        assertThat(guestWithMemberValidator.status).isEqualTo(HttpStatusCode.OK)
        assertThat(guestWithMemberValidator.headers[HttpHeaders.ETag])
            .isNotEqualTo(member.headers[HttpHeaders.ETag])
    }

    @Test
    fun guestsCanReadOnlyThePublicProjectionOfHistoricalRevisions() = withHosted {
        val game = game()
        val path = "/api/games/${game.gameId}/revisions/2"

        val guest = client.get(path)

        assertThat(guest.status).isEqualTo(HttpStatusCode.OK)
        assertThat(guest.bodyAsText()).isEqualTo(get(path, "outsider").bodyAsText())
    }

    @Test
    fun suppliedCredentialsStillRequireARegisteredAuthenticatedAccount() = withHosted {
        val game = game()
        val path = "/api/games/${game.gameId}"

        assertThat(get(path, "invalid").status).isEqualTo(HttpStatusCode.Unauthorized)
        assertThat(get(path, "new-user").status).isEqualTo(HttpStatusCode.Forbidden)
    }

    @Test
    fun publicGamesListRegisteredGamesWithoutAnAccountBeforePagination() = withHosted {
        val first = game()
        val second = game()
        service.create(listOf("Alice", "Bob", "Carol"))
        val path = "/api/games?scope=public&status=ongoing&limit=1"

        val firstPage = json.readTree(client.get(path).bodyAsText())
        val cursor = firstPage["nextCursor"].asText()
        val secondPage = json.readTree(client.get("$path&after=$cursor").bodyAsText())

        val games = firstPage["games"] + secondPage["games"]
        assertThat(games.map { it["id"].asText() }).containsExactly(first.gameId, second.gameId)
        assertThat(games.map { it["myMove"].asBoolean() }).containsExactly(false, false)
        assertThat(secondPage["nextCursor"].isNull).isTrue()
    }

    @Test
    fun guestsCannotReadGamesWithPrivateSeatTokens() = withHosted {
        val game = service.create(listOf("Alice", "Bob", "Carol"))
        val path = "/api/games/${game.gameId}"

        assertThat(client.get(path).status).isEqualTo(HttpStatusCode.NotFound)
        assertThat(client.get("$path/revisions/2").status).isEqualTo(HttpStatusCode.NotFound)
    }

    @Test
    fun guestReadsDoNotGrantAccountOrCommandAccess() = withHosted {
        val game = game()
        val command =
            client.post("/api/games/${game.gameId}/commands") {
                contentType(ContentType.Application.Json)
                setBody("""{"expectedRevision":2,"command":"bid-capital 9"}""")
            }

        assertThat(command.status).isEqualTo(HttpStatusCode.Unauthorized)
        assertThat(client.get("/api/games").status).isEqualTo(HttpStatusCode.Unauthorized)
        assertThat(client.get("/api/admin/games").status).isEqualTo(HttpStatusCode.Unauthorized)
    }

    @Test
    fun spectatorsCannotSubmitCommandsEditHistoryOrRequestPrivateQuotes() = withHosted {
        val game = game()
        val before = store.document(game.gameId)

        val command = command(game.gameId, "outsider", 2, "bid-capital 9")
        val history =
            post(
                "/api/games/${game.gameId}/history",
                "outsider",
                mapOf(
                    "expectedRevision" to 2,
                    "fromEntry" to 0,
                    "lines" to emptyList<String>(),
                ),
            )
        val quote =
            post(
                "/api/games/${game.gameId}/quote-token-purchase",
                "outsider",
                mapOf(
                    "expectedRevision" to 2,
                    "amount" to 9,
                ),
            )

        assertThat(listOf(command, history, quote).map { it.status })
            .containsExactly(
                HttpStatusCode.Forbidden,
                HttpStatusCode.Forbidden,
                HttpStatusCode.Forbidden,
            )
        assertThat(store.document(game.gameId)).isEqualTo(before)
    }

    @Test
    fun replacingPrivateBidsDoesNotInvalidateSpectatorSnapshots() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 5")
        val before = get("/api/games/${game.gameId}", "outsider")

        command(game.gameId, "alice", 2, "bid-capital 19")
        val response =
            client.get("/api/games/${game.gameId}") {
                bearerAuth("outsider")
                header(HttpHeaders.IfNoneMatch, before.headers[HttpHeaders.ETag])
            }

        assertThat(response.status).isEqualTo(HttpStatusCode.NotModified)
    }

    @Test
    fun gameListingsIdentifyEveryPlayerStillMakingASimultaneousDecision() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 5")

        val listing = json.readTree(get("/api/games?status=all", "alice").bodyAsText())

        assertThat(listing["games"].single()["actionPlayers"].map { it.asText() })
            .containsExactly("p2", "p3")
    }

    @Test
    fun gameListingsIdentifyThePlayerMakingASinglePlayerDecision() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 5")
        command(game.gameId, "bob", 2, "bid-capital 3")
        command(game.gameId, "carol", 2, "bid-capital 1")

        val listing = json.readTree(get("/api/games?status=all", "bob").bodyAsText())

        assertThat(listing["games"].single()["actionPlayers"].map { it.asText() })
            .containsExactly("p1")
    }

    @Test
    fun inactiveGameListingsHaveNoPlayersAwaitingAction() = withHosted {
        val game = game()
        post(
            "/api/admin/games/${game.gameId}/status",
            "admin",
            mapOf("expectedRevision" to 2, "action" to "cancel"),
        )

        val listing = json.readTree(get("/api/games?status=all", "alice").bodyAsText())

        assertThat(listing["games"].single()["actionPlayers"].toList()).isEmpty()
    }

    @Test
    fun administrativeListingsIdentifyActingLocalSeatsWithoutAccounts() = withHosted {
        service.create(listOf("Local Alice", "Local Bob", "Local Carol"))

        val listing = json.readTree(get("/api/admin/games?status=all", "admin").bodyAsText())

        assertThat(listing["games"].single()["actionPlayers"].map { it.asText() })
            .containsExactly("p1", "p2", "p3")
    }

    @Test
    fun nonAdminsCannotExportAllPrivateLogs() = withHosted {
        game()

        val response = get("/api/admin/logs", "alice")

        assertThat(response.status).isEqualTo(HttpStatusCode.Forbidden)
    }

    @Test
    fun bulkLogsIncludeOnlyTheSavedControllerFieldsForEachPlaytestBot() = withHosted {
        val game = ratedPlaytest()

        val page = json.readTree(get("/api/admin/logs", "admin").bodyAsText())

        val log = page.field("games").single()
        val bots = log.field("bots")
        assertThat(bots.properties().map { it.key }).containsExactly("p2", "p3")
        for ((seat, saved) in game.bots) {
            val bot = bots.field(seat.value)
            assertThat(bot.properties().map { it.key })
                .containsExactly("difficulty", "policyVersion")
            assertThat(bot.field("difficulty").string()).isEqualTo(saved.difficulty.name)
            assertThat(bot.field("policyVersion").string()).isEqualTo(saved.policyVersion)
        }
        assertThat(log.has("botRunner")).isFalse()
        assertThat(log.has("playtest")).isFalse()
        assertThat(log.toString()).doesNotContain(PLAYTEST_COMMENT)
    }

    @Test
    fun individualLogKeepsEachSeatsHistoricalPolicyVersion() = withHosted {
        val id = existingAutomatedGame().gameId
        val document = json.readTree(store.document(id)) as ObjectNode
        (document["bots"]["p3"] as ObjectNode).put("policyVersion", STRATEGY_VERSION)
        replaceDocument(id, document)

        val log = json.readTree(get("/api/admin/games/$id/log", "admin").bodyAsText())

        val bots = log.field("bots")
        assertThat(bots["p2"]["difficulty"].string()).isEqualTo("NORMAL")
        assertThat(bots["p2"]["policyVersion"].string()).isEqualTo(BOT_POLICY_VERSION)
        assertThat(bots["p3"]["policyVersion"].string()).isEqualTo(STRATEGY_VERSION)
    }

    @Test
    fun archivedLogUsesTheAssignmentsInThatArchive() = withHosted {
        val id = existingAutomatedGame().gameId
        val admin = hosted.administration
        val original = admin.log(id)
        val archive =
            admin
                .replaceLog(id, AccountId("admin"), original.revision, original.entries)
                .archives
                .single()
        val current = json.readTree(store.document(id)) as ObjectNode
        (current["bots"]["p2"] as ObjectNode).put("policyVersion", STRATEGY_VERSION)
        replaceDocument(id, current)

        val response = get("/api/admin/games/$id/log?archive=$archive", "admin")

        val bots = json.readTree(response.bodyAsText()).field("bots")
        assertThat(bots["p2"]["policyVersion"].string()).isEqualTo(BOT_POLICY_VERSION)
    }

    @Test
    fun legacyHumanOnlyDocumentExportsAnEmptyBotObject() = withHosted {
        val id = game().gameId
        val document = json.readTree(store.document(id)) as ObjectNode
        document.remove(listOf("bots", "botRunner"))
        replaceDocument(id, document)

        val log = json.readTree(get("/api/admin/games/$id/log", "admin").bodyAsText())

        assertThat(log.field("bots")).isEqualTo(json.createObjectNode())
    }

    @Test
    fun logDatesSelectTheWholeUtcDayBeforeApplyingThePageLimit() = withHosted {
        val start = Instant.parse("2026-12-26T00:00:00Z").toEpochMilli()
        val end = Instant.parse("2026-12-27T00:00:00Z").toEpochMilli()
        val ids = List(5) { game().gameId }.sorted()
        val times = listOf(start - 1, start, end, end - 1, end + 1)
        for ((id, timestamp) in ids.zip(times)) {
            store.update(id) { it.copy(createdAt = timestamp) }
        }
        val path = "/api/admin/logs?limit=1&createdFrom=2026-12-26&createdThrough=2026-12-26"

        val first = json.readTree(get(path, "admin").bodyAsText())
        val cursor = first.field("nextCursor").string()
        val last = json.readTree(get("$path&after=$cursor", "admin").bodyAsText())

        assertThat(first["games"].single()["createdAt"].longInteger()).isEqualTo(start)
        assertThat(cursor).isEqualTo(ids[1])
        assertThat(last["games"].single()["id"].string()).isEqualTo(ids[3])
        assertThat(last.field("nextCursor").isNull).isTrue()
    }

    @Test
    fun logExportCanStartFromOneDateWithoutAnEndDate() = withHosted {
        val older = game()
        store.update(older.gameId) { it.copy(createdAt = 1) }
        val recent = game()

        val page =
            json.readTree(get("/api/admin/logs?createdFrom=1970-01-02", "admin").bodyAsText())

        assertThat(page["games"].single()["id"].string()).isEqualTo(recent.gameId)
    }

    @Test
    fun logExportCanEndOnOneDateWithoutAStartDate() = withHosted {
        val older = game()
        store.update(older.gameId) { it.copy(createdAt = 1) }
        game()

        val page =
            json.readTree(get("/api/admin/logs?createdThrough=1970-01-01", "admin").bodyAsText())

        assertThat(page["games"].single()["id"].string()).isEqualTo(older.gameId)
    }

    @Test
    fun invalidLogDatesCannotSilentlyRequestTheFullExport() = withHosted {
        val invalid =
            listOf(
                "createdFrom=2026-02-29",
                "createdThrough=2026-01",
                "createdFrom=2026-12-02&createdThrough=2026-12-01",
                "createdFrom=2026-12-01&createdFrom=2026-12-02",
            )
        for (query in invalid) {
            val response = get("/api/admin/logs?$query", "admin")

            assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
        }
    }

    @Test
    fun unchangedPrivateSnapshotsReturnNotModified() = withHosted {
        val game = game()
        val first = get("/api/games/${game.gameId}", "alice")

        val response =
            client.get("/api/games/${game.gameId}") {
                bearerAuth("alice")
                header(HttpHeaders.IfNoneMatch, first.headers[HttpHeaders.ETag])
            }

        assertThat(response.status).isEqualTo(HttpStatusCode.NotModified)
        assertThat(response.bodyAsText()).isEmpty()
    }

    @Test
    fun replacingPrivateBidsDoesNotInvalidateAnotherPlayersSnapshot() = withHosted {
        val game = game()
        command(game.gameId, "alice", 2, "bid-capital 5")
        val before = get("/api/games/${game.gameId}", "bob")

        command(game.gameId, "alice", 2, "bid-capital 9")
        val response =
            client.get("/api/games/${game.gameId}") {
                bearerAuth("bob")
                header(HttpHeaders.IfNoneMatch, before.headers[HttpHeaders.ETag])
            }

        assertThat(response.status).isEqualTo(HttpStatusCode.NotModified)
    }

    @Test
    fun cancelledGamesRetainReadAccessAndRejectCommands() = withHosted {
        val game = game()
        post(
            "/api/admin/games/${game.gameId}/status",
            "admin",
            mapOf("expectedRevision" to 2, "action" to "cancel"),
        )

        val rejected = command(game.gameId, "alice", 2, "start")
        val view = json.readTree(get("/api/games/${game.gameId}", "alice").bodyAsText())

        assertThat(rejected.status).isEqualTo(HttpStatusCode.UnprocessableEntity)
        assertThat(view["status"].asText()).isEqualTo("CANCELLED")
        assertThat(view["prompt"].isNull).isTrue()
        assertThat(view["history"].toString()).contains("admin:admin")
    }

    @Test
    fun staleAdministrativeChangesLeaveTheGameUntouched() = withHosted {
        val game = game()
        val original = store.document(game.gameId)

        val response =
            post(
                "/api/admin/games/${game.gameId}/status",
                "admin",
                mapOf("expectedRevision" to 0, "action" to "abandon"),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.Conflict)
        assertThat(store.document(game.gameId)).isEqualTo(original)
    }

    @Test
    fun gameListPaginationDoesNotLoseGames() = withHosted {
        val ids = List(3) { game().gameId }.sorted()
        val first = json.readTree(get("/api/games?limit=2", "alice").bodyAsText())

        val second =
            json.readTree(
                get("/api/games?limit=2&after=${first["nextCursor"].asText()}", "alice")
                    .bodyAsText()
            )

        assertThat(
                first["games"].map { it["id"].asText() } + second["games"].map { it["id"].asText() }
            )
            .containsExactlyElementsIn(ids)
            .inOrder()
        assertThat(second["nextCursor"].isNull).isTrue()
    }

    @Test
    fun logValidationDoesNotPublishOrArchiveTheCandidate() = withHosted {
        val game = startedGame()
        val original = store.document(game.gameId)
        val log = hosted.administration.log(game.gameId)

        val response =
            post(
                "/api/admin/games/${game.gameId}/log",
                "admin",
                mapOf("expectedRevision" to 2, "entries" to log.entries, "dryRun" to true),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        assertThat(store.document(game.gameId)).isEqualTo(original)
        assertThat(store.archives(game.gameId)).isEmpty()
    }

    @Test
    fun upgradesArchiveThePrecedingFileAndAllowFurtherCommands() = withHosted {
        val game = startedGame()
        val original = store.document(game.gameId)
        val entries = hosted.administration.log(game.gameId).entries
        val upgraded = hosted.administration.replaceLog(game.gameId, AccountId("admin"), 2, entries)

        command(game.gameId, "alice", 3, "bid-capital 9")

        assertThat(upgraded.revision).isEqualTo(3)
        assertThat(store.archivedDocument(game.gameId, upgraded.archives.single()))
            .isEqualTo(original)
        assertThat(service.get(game.gameId, GameAccess.Account(AccountId("alice"))).pendingBid)
            .isEqualTo(9)
    }

    @Test
    fun historyReplacementPreservesTheCreatorChosenGameName() = withHosted {
        val name = GameName("Merchants on Friday")
        val game =
            hosted.create(
                AccountIdentity(AccountId("alice"), true),
                listOf("alice", "bob", "carol"),
                RuleOptions(),
                UndoPolicy.REGULAR_TURN,
                name,
            )
        val entries = hosted.administration.log(game.gameId).entries

        val replaced = hosted.administration.replaceLog(game.gameId, AccountId("admin"), 2, entries)

        assertThat(replaced.name).isEqualTo(name)
        assertThat(store.read(game.gameId).name).isEqualTo(name)
    }

    @Test
    fun invalidUpgradesLeaveTheActiveFileAndArchivesUntouched() = withHosted {
        val game = startedGame()
        val original = store.document(game.gameId)
        val entries = hosted.administration.log(game.gameId).entries + "p1: choose-capital venice"

        val failure =
            assertFailsWith<ServiceFailure> {
                hosted.administration.replaceLog(game.gameId, AccountId("admin"), 2, entries)
            }

        assertThat(failure.code).isEqualTo("INVALID_GAME_LOG")
        assertThat(store.document(game.gameId)).isEqualTo(original)
        assertThat(store.archives(game.gameId)).isEmpty()
    }

    @Test
    fun upgradesCannotChangeRecordedRandomOutcomes() = withHosted {
        val game = startedGame()
        val entries =
            hosted.administration.log(game.gameId).entries.filterNot { it.startsWith('!') }

        val failure =
            assertFailsWith<ServiceFailure> {
                hosted.administration.replaceLog(game.gameId, AccountId("admin"), 2, entries)
            }

        assertThat(failure.code).isEqualTo("HISTORY_RANDOMNESS_CHANGED")
        assertThat(store.read(game.gameId).revision).isEqualTo(2)
    }

    @Test
    fun incompatibleEngineFilesRemainExportableButCannotRebindOutcomes() = withHosted {
        val game = startedGame()
        val root = json.readTree(store.document(game.gameId)) as ObjectNode
        root.put("fileVersion", 4)
        (root["header"] as ObjectNode).put("rulesVersion", "obsolete-engine")
        replaceDocument(game.gameId, root)
        val old = hosted.administration.log(game.gameId)

        val failure =
            assertFailsWith<ServiceFailure> {
                hosted.administration.replaceLog(
                    game.gameId,
                    AccountId("admin"),
                    old.revision,
                    old.entries,
                )
            }

        assertThat(old.fileVersion).isEqualTo(4)
        assertThat(failure.code).isEqualTo("HISTORY_IDENTITY_UNVERIFIABLE")
        assertThat(hosted.administration.log(game.gameId)).isEqualTo(old)
        assertThat(store.archives(game.gameId)).isEmpty()
    }

    @Test
    fun purgingReclaimsTheGameAndAllArchivesButRetainsAnAuditReceipt() = withHosted {
        val game = startedGame()
        val upgrade =
            hosted.administration.replaceLog(
                game.gameId,
                AccountId("admin"),
                2,
                hosted.administration.log(game.gameId).entries,
            )

        hosted.administration.purge(game.gameId, AccountId("admin"), upgrade.revision)

        assertThat(store.ids()).isEmpty()
        assertThat(store.archives(game.gameId)).isEmpty()
        val receipts = receipts()
        assertThat(receipts).hasSize(1)
        assertThat(receipts.single()).contains("PURGE")
        assertThat(receipts.single()).doesNotContain("!shuffle")
    }

    @Test
    fun failedCheckpointWritePreservesTheActiveFile() = withHosted {
        assumeFalse(postgres)
        val game = startedGame()
        val original = store.document(game.gameId)
        val failingStore =
            FileGameStore(
                directory,
                GameWriter { path, contents ->
                    if (path.parent == directory) throw IOException("Injected storage failure")
                    AtomicGameWriter.write(path, contents)
                },
            )
        val administration =
            GameAdministration(failingStore, FileAdministrationAudit(directory.resolve("audit")))

        assertFailsWith<ServiceFailure> {
            administration.replaceLog(
                game.gameId,
                AccountId("admin"),
                2,
                administration.log(game.gameId).entries,
            )
        }

        assertThat(store.document(game.gameId)).isEqualTo(original)
    }

    @Test
    fun administrativeArchivePathsRejectTraversal() = withHosted {
        val game = game()

        val failure =
            assertFailsWith<ServiceFailure> {
                store.archivedDocument(game.gameId, "../../accounts.json")
            }

        assertThat(failure.code).isEqualTo("ARCHIVE_NOT_FOUND")
    }

    @Test
    fun playtestReportsRequireAdministratorAccess() = withHosted {
        automatedGame(playtest = true)

        val result = get("/api/admin/playtests", "alice")

        assertThat(result.status).isEqualTo(HttpStatusCode.Forbidden)
    }

    @Test
    fun studyExportIncludesOnlyConsentingGamesWithoutPrivateSeatData() = withHosted {
        automatedGame(playtest = false)
        val owner = GameAccess.Account(AccountId("alice"))
        service.withdrawPlaytest(automatedGame(playtest = true).gameId, owner)
        val stored = ratedPlaytest()

        val page = json.readTree(get("/api/admin/playtests?limit=1", "admin").bodyAsText())

        val report = page.field("games").single()
        assertThat(page.field("nextCursor").isNull).isTrue()
        assertThat(report.field("id").string()).isEqualTo(stored.id)
        assertThat(report.field("policyVersion").string())
            .isEqualTo(stored.bots.values.first().policyVersion)
        assertThat(report["response"]["comment"].asText()).isEqualTo(PLAYTEST_COMMENT)
        assertThat(report.field("status").string()).isEqualTo("ABANDONED")
        assertThat(report.field("endedAt").longInteger()).isAtLeast(stored.createdAt)
        assertThat(report.toString()).doesNotContain("alice")
        assertThat(report.has("nextGameId")).isFalse()
        assertThat(report.has("entries")).isFalse()
    }

    @Test
    fun workerTimingsAreCountedOnceEvenWhenAnAcceptedCommandIsRetried() = withHosted {
        val id = automatedGame(playtest = true).gameId
        val owner = GameAccess.Account(AccountId("alice"))
        val runner = UUID.randomUUID().toString()
        val claimed = BotAutomation.control(service, id, owner, "claim", runner, null)
        val job = claimed.observations.single()
        val operation = UUID.randomUUID().toString()
        repeat(2) {
            BotAutomation.submit(
                service,
                id,
                owner,
                runner,
                claimed.epoch,
                claimed.revision,
                job.submissionVersion,
                job.seat,
                job.decisionId,
                "bid-capital 4",
                operation,
                thinkMillis = 31,
            )
        }

        val report = store.read(id).playtestReport()

        assertThat(job.policyVersion).isEqualTo("aor-hard-2026-12-02-1")
        assertThat(report?.timedDecisions).isEqualTo(1)
        assertThat(report?.totalThinkMillis).isEqualTo(31L)
    }

    @Test
    fun notesRequireASeatEvenForAdministrators() = withHosted {
        val path = "/api/games/${game().gameId}/notes"
        val request = mapOf("text" to "Claim Venice", "expectedVersion" to 0)

        val denied =
            listOf("outsider", "admin").flatMap { actor ->
                listOf(get(path, actor).status, post(path, actor, request).status)
            }
        val guest = client.get(path)

        assertThat(denied.toSet()).containsExactly(HttpStatusCode.Forbidden)
        assertThat(guest.status).isEqualTo(HttpStatusCode.Unauthorized)
    }

    @Test
    fun notesAndVersionsArePrivateToOnePlayerInOneGame() = withHosted {
        val path = "/api/games/${game().gameId}/notes"
        val other = "/api/games/${game().gameId}/notes"
        post(path, "alice", mapOf("text" to "Bid 8", "expectedVersion" to 0))

        val bob = post(path, "bob", mapOf("text" to "Bid 4", "expectedVersion" to 0))
        val alice = get(path, "alice")
        val fresh = get(other, "alice")

        assertThat(json.readTree(bob.bodyAsText()))
            .isEqualTo(json.readTree("""{"text":"Bid 4","version":1}"""))
        assertThat(json.readTree(alice.bodyAsText()))
            .isEqualTo(json.readTree("""{"text":"Bid 8","version":1}"""))
        assertThat(json.readTree(fresh.bodyAsText()))
            .isEqualTo(json.readTree("""{"text":"","version":0}"""))
    }

    @Test
    fun savingNotesLeavesSnapshotsAndPollValidatorsUnchanged() = withHosted {
        val path = "/api/games/${game().gameId}"
        suspend fun snapshots() =
            listOf("alice", "bob", "outsider").map { actor ->
                val response = get(path, actor)
                response.headers[HttpHeaders.ETag] to json.readTree(response.bodyAsText())
            }
        val before = snapshots()

        val result = post("$path/notes", "alice", mapOf("text" to "Bid 8", "expectedVersion" to 0))
        val after = snapshots()

        assertThat(result.status).isEqualTo(HttpStatusCode.OK)
        assertThat(after).isEqualTo(before)
    }

    @Test
    fun savingNotesOnAnOlderGamePreservesPendingBidsAndContinuedPlay() = withHosted {
        val id = game().gameId
        command(id, "alice", 2, "bid-capital 8")
        val original = store.read(id)
        val old = json.readTree(store.document(id)) as ObjectNode
        old.remove("notes")
        replaceDocument(id, old)

        val result =
            post("/api/games/$id/notes", "alice", mapOf("text" to "Venice", "expectedVersion" to 0))
        val saved = GameDocuments.read(id, store.document(id))
        command(id, "bob", 2, "bid-capital 4")
        command(id, "carol", 2, "bid-capital 2")
        val continued = GameDocuments.read(id, store.document(id))

        assertThat(result.status).isEqualTo(HttpStatusCode.OK)
        assertThat(saved.copy(notes = emptyMap())).isEqualTo(original)
        assertThat(continued.state().stage).isEqualTo(Stage.CAPITAL_CHOICE)
        assertThat(continued.notes)
            .containsExactly(PlayerId("p1"), PlayerNotes("Venice", version = 1))
    }

    @Test
    fun historyReplacementKeepsNotesPrivateAndPreservesTheirVersion() = withHosted {
        val id = game().gameId
        val path = "/api/games/$id/notes"
        post(path, "bob", mapOf("text" to "Keep this private", "expectedVersion" to 0))
        val entries = hosted.administration.log(id).entries

        val replaced = hosted.administration.replaceLog(id, AccountId("admin"), 2, entries)
        val notes = get(path, "bob")

        assertThat(json.writeValueAsString(replaced)).doesNotContain("Keep this private")
        assertThat(json.readTree(notes.bodyAsText()))
            .isEqualTo(json.readTree("""{"text":"Keep this private","version":1}"""))
    }

    @Test
    fun automatedSeatsCannotBeSelectedAsNoteAuthors() = withHosted {
        val id = existingAutomatedGame().gameId

        val response =
            post(
                "/api/games/$id/notes",
                "alice",
                mapOf("seat" to "p2", "text" to "Bid 7", "expectedVersion" to 0),
            )

        assertThat(response.status).isEqualTo(HttpStatusCode.BadRequest)
        assertThat(store.read(id).notes).isEmpty()
    }

    @Test
    fun feedbackContainsTheAuthorsVisibleHistoryAtTheRequestedRevision() = withHosted {
        val game = game().gameId
        val before = json.readTree(get("/api/games/$game", "alice").bodyAsText())
        command(game, "alice", 2, "bid-capital 5")
        command(game, "bob", 2, "bid-capital 3")
        command(game, "carol", 2, "bid-capital 1")
        val id = UUID.randomUUID()

        val response = post("/api/games/$game/feedback", "alice", feedbackRequest(id, revision = 2))

        val report = json.readTree(get("/api/admin/feedback/$id", "admin").bodyAsText())
        assertThat(response.status).isEqualTo(HttpStatusCode.Created)
        assertThat(report["gameLog"]["history"]).isEqualTo(before["history"])
        assertThat(report["gameLog"]["events"]).isEqualTo(before["events"])
        assertThat(report["gameLog"]["history"].toString()).contains("<hidden>")
        assertThat(report["summary"]["playerName"].asText()).isEqualTo("@alice")
        assertThat(report["summary"]["revision"].asInt()).isEqualTo(2)
        assertThat(report["imagePng"].isNull).isTrue()
    }

    @Test
    fun feedbackRequiresTheReportingPlayersSeatEvenForAdministrators() = withHosted {
        val game = game().gameId
        val responses =
            listOf("outsider", "admin").map { actor ->
                post("/api/games/$game/feedback", actor, feedbackRequest()).status
            }
        assertThat(responses).containsExactly(HttpStatusCode.Forbidden, HttpStatusCode.Forbidden)
    }

    @Test
    fun feedbackInboxRequiresAdministratorAuthorityAtEveryEndpoint() = withHosted {
        val id = UUID.randomUUID()
        val endpoints = listOf("", "/count", "/$id", "/$id/download")
        val reads = endpoints.map { endpoint ->
            get("/api/admin/feedback$endpoint", "alice").status
        }
        val update = post("/api/admin/feedback/$id/review", "alice", emptyMap<String, String>())

        assertThat(reads.toSet()).containsExactly(HttpStatusCode.Forbidden)
        assertThat(update.status).isEqualTo(HttpStatusCode.Forbidden)
    }

    @Test
    fun feedbackDownloadIncludesAnOfflineReportLogAndSelectedCrop() = withHosted {
        val game = game().gameId
        val id = UUID.randomUUID()
        val image =
            ByteArrayOutputStream()
                .also { bytes ->
                    ImageIO.write(BufferedImage(3, 2, BufferedImage.TYPE_INT_RGB), "PNG", bytes)
                }
                .toByteArray()
        val request =
            feedbackRequest(id) + ("imagePng" to Base64.getEncoder().encodeToString(image))
        post("/api/games/$game/feedback", "bob", request)

        val response = get("/api/admin/feedback/$id/download", "admin")

        val files =
            ZipInputStream(response.bodyAsBytes().inputStream()).use { zip ->
                buildMap {
                    while (true) {
                        val entry = zip.nextEntry ?: break
                        put(entry.name, zip.readBytes())
                    }
                }
            }
        assertThat(response.headers[HttpHeaders.CacheControl]).isEqualTo("no-store")
        assertThat(files.keys).containsExactly("report.md", "game-log.json", "selected-area.png")
        assertThat(files["report.md"]?.decodeToString()).contains("A preview looked wrong.")
        assertThat(files["selected-area.png"]).isEqualTo(image)
        assertThat(json.readTree(files["game-log.json"])["history"].isArray).isTrue()
        val count = json.readTree(get("/api/admin/feedback/count", "admin").bodyAsText())
        assertThat(count["waitingCount"].asInt()).isEqualTo(1)
    }

    @Test
    fun feedbackReviewClearsWaitingBadgeButLeavesReportDownloadable() = withHosted {
        val game = game().gameId
        val id = UUID.randomUUID()
        post("/api/games/$game/feedback", "carol", feedbackRequest(id))

        val response = post("/api/admin/feedback/$id/review", "admin", emptyMap<String, String>())

        val waiting = json.readTree(get("/api/admin/feedback?status=waiting", "admin").bodyAsText())
        val all = json.readTree(get("/api/admin/feedback", "admin").bodyAsText())
        assertThat(response.status).isEqualTo(HttpStatusCode.OK)
        assertThat(waiting["waitingCount"].asInt()).isEqualTo(0)
        assertThat(waiting["reports"].size()).isEqualTo(0)
        assertThat(all["reports"].single()["reviewed"].asBoolean()).isTrue()
        assertThat(get("/api/admin/feedback/$id/download", "admin").status)
            .isEqualTo(HttpStatusCode.OK)
    }

    @Test
    fun feedbackRejectsMalformedImagesWithoutCreatingAReport() = withHosted {
        val game = game().gameId
        val response =
            post("/api/games/$game/feedback", "bob", feedbackRequest() + ("imagePng" to "dGV4dA=="))
        val count = json.readTree(get("/api/admin/feedback/count", "admin").bodyAsText())

        assertThat(json.readTree(response.bodyAsText())["code"].asText())
            .isEqualTo("INVALID_FEEDBACK_IMAGE")
        assertThat(count["waitingCount"].asInt()).isEqualTo(0)
    }

    private fun feedbackRequest(id: UUID = UUID.randomUUID(), revision: Int = 2): Map<String, Any> =
        mapOf(
            "operationId" to id.toString(),
            "revision" to revision,
            "message" to "A preview looked wrong.",
        )

    private fun withHosted(block: suspend HostedFixture.() -> Unit) =
        HostedFixture(postgres).use { fixture ->
            testApplication {
                application { module(fixture.service, fixture.hosted) }
                fixture.client = client
                fixture.block()
            }
        }
}

private const val PLAYTEST_COMMENT = "Venice overpaid for turn order."

private fun rating(game: StoredGame): PlaytestResponse =
    PlaytestResponse(game.revision, skip = false, difficulty = 4, comment = PLAYTEST_COMMENT)

private class HostedFixture(postgres: Boolean) : AutoCloseable {
    private val sql = if (postgres) PostgresFixture() else null
    val directory: Path = Files.createTempDirectory("aor-hosted-test-")
    val store: ManagedGameStore = sql?.store ?: FileGameStore(directory)
    val service = GameService(store, GameDriver(FixedRandom()))
    val accounts: AccountStore =
        sql?.accounts ?: FileAccountStore(directory.resolve("accounts.json"))
    val hosted: HostedServices
    lateinit var client: HttpClient

    init {
        listOf("admin", "alice", "bob", "carol", "outsider").forEach { id ->
            accounts.register(AccountId(id), id)
        }
        accounts.allowCreation(AccountId("alice"), true)
        hosted =
            HostedServices(
                service,
                accounts,
                IdentityVerifier { token ->
                    if (token == "invalid") throw ServiceFailure(401, "UNAUTHORIZED")
                    AccountIdentity(AccountId(token), token != "unverified")
                },
                setOf(AccountId("admin")),
                GameCreationPolicy.APPROVED,
                PublicApplicationConfig("firebase", emptyMap(), 5000),
                GameAdministration(
                    store,
                    sql?.audit ?: FileAdministrationAudit(directory.resolve("audit")),
                    transactions = sql?.database ?: FileTransactions,
                ),
                sql?.database ?: FileTransactions,
            )
    }

    fun reopenedAccounts(): AccountStore =
        sql?.let {
            PostgresAccountStore((it.reopened().store as PostgresGameStore).database)
        } ?: FileAccountStore(directory.resolve("accounts.json"))

    fun replaceDocument(id: String, root: ObjectNode) {
        if (sql == null) {
            Files.writeString(directory.resolve("$id.json"), root.toString())
        } else {
            val metadata =
                root.deepCopy().apply {
                    remove(listOf("id", "revision", "revisions", "memberships", "credentials"))
                }
            sql.database.write { connection ->
                connection
                    .prepareStatement(
                        "UPDATE games SET document = ?::jsonb, storage_version = storage_version + 1 WHERE id = ?::uuid"
                    )
                    .use { statement ->
                        statement.setString(1, metadata.toString())
                        statement.setString(2, id)
                        statement.executeUpdate()
                    }
            }
        }
    }

    fun receipts(): List<String> =
        sql?.database?.read { connection ->
            connection.createStatement().use { statement ->
                statement.executeQuery("SELECT row_to_json(a) FROM administration_audit a").use {
                    rows ->
                    buildList {
                        while (rows.next()) {
                            add(rows.getString(1))
                        }
                    }
                }
            }
        }
            ?: Files.list(directory.resolve("audit")).use { paths ->
                paths.map(Files::readString).toList()
            }

    override fun close() {
        sql?.close()
        directory.toFile().deleteRecursively()
    }

    fun game() =
        hosted.create(
            AccountIdentity(AccountId("alice"), true),
            listOf("alice", "bob", "carol"),
            RuleOptions(),
            UndoPolicy.REGULAR_TURN,
        )

    fun automatedGame(playtest: Boolean): CreatedGame =
        service.createRegistered(
            players = listOf(hosted.account(AccountIdentity(AccountId("alice"), true))),
            creator = AccountId("alice"),
            rules = RuleOptions(),
            policy = UndoPolicy.REGULAR_TURN,
            bots =
                listOf(
                    AutomatedPlayerRequest("Automated 1"),
                    AutomatedPlayerRequest("Automated 2"),
                ),
            playtest = playtest,
        )

    fun abandonedPlaytest(): StoredGame {
        val game = store.read(automatedGame(playtest = true).gameId)
        service.abandonment(
            game.id,
            GameAccess.Account(AccountId("alice")),
            expectedRevision = game.revision,
            operationId = UUID.randomUUID().toString(),
            operation = AbandonmentOperation.PROPOSE,
            requestId = null,
        )
        return store.read(game.id)
    }

    fun ratedPlaytest(): StoredGame {
        val game = abandonedPlaytest()
        service.answerPlaytest(game.id, GameAccess.Account(AccountId("alice")), rating(game))
        return store.read(game.id)
    }

    /** Persists a game supported before online creation stopped offering automated seats. */
    fun existingAutomatedGame(): CreatedGame {
        val created = automatedGame(playtest = false)
        val root = json.readTree(store.document(created.gameId)) as ObjectNode
        for ((_, bot) in root["bots"].properties()) {
            (bot as ObjectNode).put("difficulty", "NORMAL").put("policyVersion", BOT_POLICY_VERSION)
        }
        replaceDocument(created.gameId, root)
        return created
    }

    fun startedGame(): CreatedGame = game()

    suspend fun get(path: String, token: String) = client.get(path) { bearerAuth(token) }

    suspend fun post(path: String, token: String, body: Any) =
        client.post(path) {
            bearerAuth(token)
            contentType(ContentType.Application.Json)
            setBody(json.writeValueAsString(body))
        }

    suspend fun command(id: String, actor: String, revision: Int, text: String) =
        post(
            "/api/games/$id/commands",
            actor,
            mapOf("expectedRevision" to revision, "command" to text),
        )
}
