package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.BotCandidate
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotEconomicFeature
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.JointPolicyScope
import java.nio.file.Files
import java.nio.file.Path
import kotlin.test.Test
import kotlin.test.assertFailsWith

class ExactFourMarketPreviewPolicyTest {
    private val players = (1..4).map { number -> Player(PlayerId("p$number"), "Player $number") }
    private val seat = players.first().id
    private val rules =
        RuleOptions(
            deckModification = true,
            initialCard = InitialCardRule.NO_CRUSADES,
            immediateMasterArtDiscard = true,
        )

    @Test
    fun theExactPolicyAddsMarkerIncomeInTheFirstTwoEpochs() {
        val policy = ExactFourMarketPreviewPolicy.read(asset)
        val view = GameState(GameHeader(players, seat)).viewForDecision(seat).copy(rules = rules)
        val candidate = "place 3 florence"
        val observation =
            BotObservation(
                playerId = seat.value,
                decision = "expand",
                context = emptyMap(),
                availableCash = 30,
                availableTokens = 6,
                candidates =
                    listOf(
                        BotCandidate("pass", emptyMap()),
                        BotCandidate(
                            candidate,
                            mapOf(BotEconomicFeature.MARKET_MARKER_INCOME.key to 4.0),
                        ),
                    ),
                rulesVersion = JointPolicyScope.RULES_VERSION,
                dataVersion = JointPolicyScope.DATA_VERSION,
                configuration = JointPolicyScope.configuration,
            )

        val selections =
            (1..3).map { epoch ->
                policy.choose(view.copy(currentEpoch = epoch), observation, seed = 17)
            }

        assertThat(selections).containsExactly(candidate, candidate, "pass").inOrder()
    }

    @Test
    fun localCreationBindsNewSeatsToTheExactAsset() {
        val directory = Files.createTempDirectory("aor-exact-four-profile-")
        try {
            val service =
                createConfiguredGameService(
                    mapOf(
                        "AOR_DATA_DIR" to directory.toString(),
                        "AOR_EXACT_FOUR_MARKET_CONTROL_ASSET" to asset.toString(),
                    )
                )

            val game =
                service.create(
                    listOf("Host"),
                    rules = rules,
                    bots =
                        List(3) { index ->
                            AutomatedPlayerRequest("Automata $index", BotDifficulty.HARD)
                        },
                )

            val stored = service.store.read(game.gameId)
            assertThat(stored.bots.values.map(AutomatedPlayer::policyVersion))
                .containsExactly(
                    "aor-market-control-exact-four-hard-1",
                    "aor-market-control-exact-four-hard-1",
                    "aor-market-control-exact-four-hard-1",
                )
            assertThat(stored.bots.values.map(AutomatedPlayer::policyAssetSha256).distinct())
                .containsExactly("9c9e508bfc220ea364fd328a9b867e0664fd05495ee64f245638a08786799451")
        } finally {
            directory.toFile().deleteRecursively()
        }
    }

    @Test
    fun theProfileAcceptsOnlyItsQualifiedRuleConfiguration() {
        val profile = ServerBotProfile.MARKET_CONTROL_EXACT_FOUR_HARD_1
        val alternatives =
            listOf(
                rules,
                rules.copy(map = MapRule.EUROPEAN),
                rules.copy(drawThreeKeepTwo = true),
                rules.copy(deckModification = false),
                rules.copy(immediateMasterArtDiscard = false),
                rules.copy(initialCard = InitialCardRule.ANY),
            )

        val supported = alternatives.filter { profile.supports(4, it) }

        assertThat(supported).containsExactly(rules)
    }

    @Test
    fun replacingThePinnedAssetIsRejected() {
        val otherAsset = Files.createTempFile("aor-unqualified-joint-", ".json")
        try {
            Files.writeString(otherAsset, "{}")

            val failure =
                assertFailsWith<IllegalArgumentException> {
                    ExactFourMarketPreviewPolicy.read(otherAsset)
                }

            assertThat(failure).hasMessageThat().contains("exact evaluated four-player joint asset")
        } finally {
            Files.deleteIfExists(otherAsset)
        }
    }

    private companion object {
        val asset: Path = Path.of("../web/src/ai/jointModel.json").toAbsolutePath().normalize()
    }
}
