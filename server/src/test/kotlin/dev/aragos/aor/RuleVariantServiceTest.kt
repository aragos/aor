package dev.aragos.aor

import com.fasterxml.jackson.databind.node.ObjectNode
import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertFailsWith

class RuleVariantServiceTest {
    @Test
    fun openingReturnSurvivesRestartAndRemainsPrivate() {
        val directory = Files.createTempDirectory("aor-opening-")
        try {
            val random = FixedRandom()
            val service = createGameService(directory, random)
            val created =
                service.create(
                    listOf("Alice", "Bob", "Carol"),
                    RuleOptions(drawThreeKeepTwo = true, initialCard = InitialCardRule.NO_EVENTS),
                )
            val ownerToken = created.links.first().path.substringAfter("#token=")
            val otherToken = created.links[1].path.substringAfter("#token=")
            val opening = service.get(created.gameId, ownerToken)
            val card = opening.game.hand.first()
            val command = "return-card ${card.reference}"
            val returned = service.submit(created.gameId, ownerToken, opening.revision, command)
            val restarted =
                createGameService(
                    directory,
                    object : SetupRandom {
                        override fun shuffle(cards: List<String>): List<String> =
                            error("Reload must not shuffle.")

                        override fun roll(count: Int): List<DieRoll> =
                            error("Reload must not roll.")
                    },
                )
            val owner = restarted.get(created.gameId, ownerToken)
            val other = restarted.get(created.gameId, otherToken)

            assertThat(owner).isEqualTo(returned)
            assertThat(owner.game.hand).hasSize(2)
            assertThat(other.game.hand).hasSize(3)
            assertThat(random.shuffles).isEqualTo(2)
            assertThat(owner.history).contains("p1: $command")
            assertThat(other.history).contains("p1: return-card <hidden>")
            assertThat(owner.events.single { it.kind == HistoryEventKind.RETURN_CARD }.card)
                .isEqualTo(card.definition.id)
            assertThat(other.events.single { it.kind == HistoryEventKind.RETURN_CARD }.card)
                .isNull()
            assertThat(other.legalChoices.commands).hasSize(3)
            assertThat(owner.prompt?.messageId).isEqualTo("prompt.bid-capital")
            assertThat(other.prompt?.messageId).isEqualTo("prompt.return-card")
        } finally {
            directory.toFile().deleteRecursively()
        }
    }

    @Test
    fun independentlyReviewedOpeningChoicesAndBidsCanOverlap() {
        val directory = Files.createTempDirectory("aor-opening-bids-")
        try {
            val service = createGameService(directory, FixedRandom())
            val created =
                service.create(
                    listOf("Alice", "Bob", "Carol"),
                    RuleOptions(drawThreeKeepTwo = true),
                )
            val id = created.gameId
            val tokens = created.links.map { it.path.substringAfter("#token=") }
            val openings = tokens.map { service.get(id, it) }
            assertThat(openings.flatMap { it.game.hand }.map { it.definition.id }.distinct())
                .hasSize(9)
            assertThat(openings.map { it.prompt?.players?.size }).containsExactly(3, 3, 3)

            val kept =
                service.submit(
                    id,
                    tokens[2],
                    openings[2].revision,
                    "return-card ${openings[2].game.hand.first().reference}",
                )
            val early = service.submit(id, tokens[2], kept.revision, "bid-capital 7")
            assertThat(early.revision).isEqualTo(kept.revision)
            assertThat(early.pendingBid).isEqualTo(7)
            assertThat(early.prompt?.players).containsExactly(PlayerId("p1"), PlayerId("p2"))

            val restored = createGameService(directory, FixedRandom())
            assertThat(restored.get(id, tokens[2])).isEqualTo(early)
            val other = restored.get(id, tokens[0])
            assertThat(other.pendingBid).isNull()
            assertThat(other.game.revealedBids).isEmpty()
            assertThat(other.history.none { it.contains("bid-capital") }).isTrue()

            val alice =
                restored.submit(
                    id,
                    tokens[0],
                    openings[0].revision,
                    "return-card ${openings[0].game.hand.first().reference}",
                )
            val bob =
                restored.submit(
                    id,
                    tokens[1],
                    openings[1].revision,
                    "return-card ${openings[1].game.hand.first().reference}",
                )
            assertThat(bob.game.stage).isEqualTo(Stage.BIDDING)
            val replacement =
                restored.submit(
                    id,
                    tokens[2],
                    early.revision,
                    "bid-capital 9",
                    early.submissionVersion,
                )
            assertThat(replacement.pendingBid).isEqualTo(9)
            val staleWrite =
                assertFailsWith<ServiceFailure> {
                    restored.submit(
                        id,
                        tokens[2],
                        early.revision,
                        "bid-capital 8",
                        early.submissionVersion,
                    )
                }
            assertThat(staleWrite.code).isEqualTo("STALE_SUBMISSION")

            restored.submit(id, tokens[0], alice.revision, "bid-capital 2")
            val revealed = restored.submit(id, tokens[1], bob.revision, "bid-capital 3")
            assertThat(revealed.game.revealedBids)
                .containsExactly(PlayerId("p1"), 2, PlayerId("p2"), 3, PlayerId("p3"), 9)
            assertThat(revealed.game.stage).isEqualTo(Stage.CAPITAL_CHOICE)
            assertThat(revealed.prompt?.players).containsExactly(PlayerId("p3"))
        } finally {
            directory.toFile().deleteRecursively()
        }
    }

    @Test
    fun aGameWithoutTheParallelDealFlagLoadsAndContinuesItsRecordedDeal() {
        val players = (1..5).map { Player(PlayerId("p$it"), "Player $it") }
        val header = GameHeader(players, players.first().id, parallelOpeningReturns = false)
        val driver = GameDriver(FixedRandom())
        val stored =
            driver.create(
                "eec5e85b-e55f-44c5-a41a-5d88ddcec777",
                header,
                credentials =
                    players.associate { it.id to it.id.value.last().toString().repeat(64) },
                rules =
                    RuleOptions(
                        initialCard = InitialCardRule.COMMODITY_ONLY,
                        drawThreeKeepTwo = true,
                    ),
            )
        val first = players.first().id
        val returned =
            driver.submit(
                stored,
                first,
                "return-card ${stored.state().playerState(first).hand.first().reference}",
            )
        val document = json.readTree(GameDocuments.write(returned))
        (document["header"] as ObjectNode).remove("parallelOpeningReturns")

        val restored = GameDocuments.read(stored.id, document)

        assertThat(restored.state()).isEqualTo(returned.state())
        assertThat(restored.state().playerState(PlayerId("p2")).hand).hasSize(3)
        assertThat(restored.state().playerState(PlayerId("p3")).hand).isEmpty()
        val bidding =
            players.drop(1).fold(restored) { game, player ->
                driver.submit(
                    game,
                    player.id,
                    "return-card ${game.state().playerState(player.id).hand.first().reference}",
                )
            }
        val revealed =
            players.foldIndexed(bidding) { index, game, player ->
                driver.submit(game, player.id, "bid-capital $index")
            }
        assertThat(revealed.state().stage).isEqualTo(Stage.CAPITAL_CHOICE)
    }

    @Test
    fun creationVariantsAreRecordedAndSurviveRestart() {
        val directory = Files.createTempDirectory("aor-variants-")
        try {
            val options =
                RuleOptions(
                    deckModification = true,
                    initialCard = InitialCardRule.NO_EVENTS,
                    immediateMasterArtDiscard = true,
                    map = MapRule.EUROPEAN,
                )
            val service = createGameService(directory)
            val created = service.create(listOf("Alice", "Bob", "Carol"), options)
            val token = created.links.first().path.substringAfter("#token=")
            val before = service.get(created.gameId, token)
            val after = createGameService(directory).get(created.gameId, token)

            assertThat(after.game.rules).isEqualTo(options)
            assertThat(after).isEqualTo(before)
            assertThat(after.history)
                .containsAtLeastElementsIn(
                    options.configurationCommands().map { "p1: ${it.toText()}" }
                )
            assertThat(after.game.stage).isEqualTo(Stage.BIDDING)
            assertThat(after.history).contains("p1: start")
        } finally {
            directory.toFile().deleteRecursively()
        }
    }
}
