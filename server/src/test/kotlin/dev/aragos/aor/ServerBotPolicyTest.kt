package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.BOT_POLICY_VERSION
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotObservation
import dev.aragos.aor.ai.LocalTokenNeighborMixture
import dev.aragos.aor.ai.TokenNeighborAdmission
import dev.aragos.aor.ai.TokenNeighborQuote
import java.nio.file.Files
import java.util.UUID
import kotlin.test.Test
import kotlin.test.assertFailsWith

class ServerBotPolicyTest {
    @Test
    fun anExplicitQuotedProposalRetainsItsAuthorityQuoteThroughPrivateSubmission(): Unit =
        ProfileFixture(
                policyProfile = ServerBotProfile.COORDINATED_ROBUST_SUPPORT_1,
                quotedTokenAmount = 37,
            )
            .use { fixture ->
                fixture.prepareTokenWindow()
                val work = fixture.claim()
                val job = work.observations.single()

                fixture.submit(work, job, "buy-tokens 37")

                assertThat(job.observation.candidates.map { it.command }).contains("buy-tokens 37")
                assertThat(job.proposal?.command).isEqualTo("buy-tokens 37")
                assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids.keys)
                    .containsExactly(job.seat)
            }

    @Test
    fun onlyNewCompatibleHardSeatsReceiveTheExplicitProfile(): Unit =
        ProfileFixture().use { fixture ->
            val bots = fixture.service.store.read(fixture.game.gameId).bots.values

            assertThat(bots.map(AutomatedPlayer::policyVersion))
                .containsExactlyElementsIn(
                    List(3) { ServerBotProfile.COORDINATED_83_SUPPORT_1.version }
                )
        }

    @Test
    fun normalSeatsRetainTheLegacyWorkerIdentity(): Unit =
        ProfileFixture(difficulty = BotDifficulty.NORMAL).use { fixture ->
            val job = fixture.claim().observations.first()

            assertThat(job.proposal).isNull()
            assertThat(fixture.policy.calls).isEmpty()
            assertThat(
                    fixture.service.store.read(fixture.game.gameId).bots.values.map {
                        it.policyVersion
                    }
                )
                .containsExactlyElementsIn(List(3) { BOT_POLICY_VERSION })
        }

    @Test
    fun anotherSetupRetainsTheLegacyWorkerIdentity(): Unit =
        ProfileFixture(rules = RuleOptions()).use { fixture ->
            val job = fixture.claim().observations.first()

            assertThat(job.proposal).isNull()
            assertThat(fixture.policy.calls).isEmpty()
        }

    @Test
    fun unpackedHardSetupReceivesTheRegisteredBroadPolicy() {
        val broad =
            OfferedProfile(assetSha256 = "b".repeat(64), profile = ServerBotProfile.BROAD_HARD_1)
        ProfileFixture(rules = RuleOptions(map = MapRule.EUROPEAN), broadPolicy = broad).use {
            fixture ->
            val proposal = fixture.claim().observations.single().proposal

            assertThat(proposal?.profile).isEqualTo(ServerBotProfile.BROAD_HARD_1.version)
            assertThat(proposal?.assetSha256).isEqualTo(broad.assetSha256)
            assertThat(fixture.policy.calls).isEmpty()
        }
    }

    @Test
    fun threePlayerHardSetupUsesTheSpecialistBeforeTheBroadPolicy() {
        val broad = OfferedProfile(profile = ServerBotProfile.BROAD_HARD_1)
        val specialist =
            OfferedProfile(
                assetSha256 = "c".repeat(64),
                profile = ServerBotProfile.THREE_PLAYER_HARD_1,
            )
        ProfileFixture(
                playerCount = 3,
                rules = RuleOptions(map = MapRule.EUROPEAN),
                broadPolicy = broad,
                threePlayerPolicy = specialist,
            )
            .use { fixture ->
                val proposal = fixture.claim().observations.single().proposal

                assertThat(proposal?.profile)
                    .isEqualTo(ServerBotProfile.THREE_PLAYER_HARD_1.version)
                assertThat(proposal?.assetSha256).isEqualTo(specialist.assetSha256)
                assertThat(broad.calls).isEmpty()
            }
    }

    @Test
    fun fivePlayerHardSetupUsesTheContinuationModelBeforeTheBroadPolicy() {
        val broad = OfferedProfile(profile = ServerBotProfile.BROAD_HARD_1)
        val continuation =
            OfferedProfile(
                assetSha256 = "d".repeat(64),
                profile = ServerBotProfile.CONTINUATION_HARD_1,
            )
        ProfileFixture(
                playerCount = 5,
                rules = RuleOptions(map = MapRule.EUROPEAN),
                broadPolicy = broad,
                variantPolicies = listOf(continuation),
            )
            .use { fixture ->
                val proposal = fixture.claim().observations.first().proposal

                assertThat(proposal?.profile).isEqualTo(continuation.profile.version)
                assertThat(proposal?.assetSha256).isEqualTo(continuation.assetSha256)
                assertThat(broad.calls).isEmpty()
            }
    }

    @Test
    fun marketControlPreviewSupportsBothThreePlayerOpenings() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_3_V2
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val counts = (3..6).filter { count -> openings.all { profile.supports(count, it) } }

        assertThat(counts).containsExactly(3)
    }

    @Test
    fun higherDrawThreeMarkerWeightIsScopedToThreePlayers() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_3_V3
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedSetups =
            (3..6).flatMap { count ->
                openings.filter { profile.supports(count, it) }.map { count to it }
            }

        assertThat(supportedSetups).containsExactly(3 to RuleOptions(drawThreeKeepTwo = true))
    }

    @Test
    fun marketControlPreviewUsesTheQualifiedFourPlayerConfigurations() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_4_V3
        val supportedCounts = (3..6).filter { profile.supports(it, RuleOptions()) }

        assertThat(supportedCounts).containsExactly(4)
    }

    @Test
    fun marketControlPreviewLeavesTheCoordinatedSetupToItsOwnProfile() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_4_V3
        val coordinated =
            RuleOptions(
                deckModification = true,
                initialCard = InitialCardRule.NO_CRUSADES,
                immediateMasterArtDiscard = true,
            )

        assertThat(profile.supports(4, coordinated)).isFalse()
    }

    @Test
    fun marketControlPreviewIsScopedToFivePlayers() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V2
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedCounts =
            (3..6).filter { count -> openings.all { profile.supports(count, it) } }

        assertThat(supportedCounts).containsExactly(5)
    }

    @Test
    fun secureMarketBiddingPreviewIsScopedToFivePlayerDrawThreeOpenings() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V3
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedSetups =
            (3..6).flatMap { count ->
                openings.filter { profile.supports(count, it) }.map { count to it }
            }

        assertThat(supportedSetups).containsExactly(5 to RuleOptions(drawThreeKeepTwo = true))
    }

    @Test
    fun narrowerBiddingPreviewIsScopedToFivePlayerDrawThreeOpenings() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V5
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedSetups =
            (3..6).flatMap { count ->
                openings.filter { profile.supports(count, it) }.map { count to it }
            }

        assertThat(supportedSetups).containsExactly(5 to RuleOptions(drawThreeKeepTwo = true))
    }

    @Test
    fun reducedLowBidResponsePreviewIsScopedToFivePlayerSingleCardOpenings() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V4
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedSetups =
            (3..6).flatMap { count ->
                openings.filter { profile.supports(count, it) }.map { count to it }
            }

        assertThat(supportedSetups).containsExactly(5 to RuleOptions())
    }

    @Test
    fun narrowerBiddingPreviewIsScopedToFivePlayerSingleCardOpenings() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V6
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedSetups =
            (3..6).flatMap { count ->
                openings.filter { profile.supports(count, it) }.map { count to it }
            }

        assertThat(supportedSetups).containsExactly(5 to RuleOptions())
    }

    @Test
    fun marketControlPreviewIsScopedToSixPlayers() {
        val profile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_6_V2
        val openings = listOf(RuleOptions(), RuleOptions(drawThreeKeepTwo = true))
        val supportedCounts =
            (3..6).filter { count -> openings.all { profile.supports(count, it) } }

        assertThat(supportedCounts).containsExactly(6)
    }

    @Test
    fun savedBroadHardSeatReopensWithItsOriginalAssetWhenContinuationIsAvailable() {
        val broad = OfferedProfile(profile = ServerBotProfile.BROAD_HARD_1)
        val continuation =
            OfferedProfile(
                assetSha256 = "d".repeat(64),
                profile = ServerBotProfile.CONTINUATION_HARD_1,
            )
        ProfileFixture(rules = RuleOptions(), playerCount = 5, broadPolicy = broad).use { fixture ->
            val store = fixture.service.store
            store.update(fixture.game.gameId) { original ->
                GameDocuments.read(original.id, GameDocuments.write(original))
            }
            val reopened =
                GameService(
                    store,
                    fixture.service.driver,
                    broadBotPolicy = broad,
                    variantBotPolicies = listOf(continuation),
                )

            val proposal = fixture.claim(reopened).observations.first().proposal

            assertThat(proposal?.profile).isEqualTo(broad.profile.version)
            assertThat(proposal?.assetSha256).isEqualTo(broad.assetSha256)
            assertThat(continuation.calls).isEmpty()
        }
    }

    @Test
    fun savedReligionSeatKeepsItsProfileWhenInitiativeUsesTheSameAsset() {
        val religion = OfferedProfile(profile = ServerBotProfile.RELIGION_RESPONSE_HARD_6)
        val initiative =
            OfferedProfile(
                assetSha256 = religion.assetSha256,
                profile = ServerBotProfile.INITIATIVE_RESPONSE_HARD_6,
            )
        ProfileFixture(playerCount = 6, variantPolicies = listOf(religion)).use { fixture ->
            val store = fixture.service.store
            store.update(fixture.game.gameId) { original ->
                GameDocuments.read(original.id, GameDocuments.write(original))
            }
            val reopened =
                GameService(
                    store,
                    fixture.service.driver,
                    variantBotPolicies = listOf(initiative, religion),
                )

            val proposal = fixture.claim(reopened).observations.first().proposal

            assertThat(proposal?.profile).isEqualTo(religion.profile.version)
            assertThat(proposal?.assetSha256).isEqualTo(religion.assetSha256)
            assertThat(initiative.calls).isEmpty()
        }
    }

    @Test
    fun savedThreePlayerMarketSeatKeepsItsProfileAfterTheBiddingUpgrade() =
        assertSavedMarketProfile(
            playerCount = 3,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_3,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_3_V2,
        )

    @Test
    fun savedThreePlayerDrawThreeSeatKeepsItsProfileAfterTheMarkerWeightUpgrade() =
        assertSavedMarketProfile(
            playerCount = 3,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_3_V2,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_3_V3,
            rules = RuleOptions(drawThreeKeepTwo = true),
        )

    @Test
    fun savedFourPlayerMarketSeatKeepsItsOriginalProfileAfterTheUpgrade() =
        assertSavedMarketProfile(
            playerCount = 4,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_4,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_4_V2,
        )

    @Test
    fun savedFourPlayerV2SeatKeepsItsProfileAfterTheBiddingUpgrade() =
        assertSavedMarketProfile(
            playerCount = 4,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_4_V2,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_4_V3,
        )

    @Test
    fun savedFivePlayerMarketSeatKeepsItsOriginalProfileAfterTheUpgrade() =
        assertSavedMarketProfile(
            playerCount = 5,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V2,
        )

    @Test
    fun savedFivePlayerDrawThreeSeatKeepsItsOriginalProfileAfterTheUpgrade() =
        assertSavedMarketProfile(
            playerCount = 5,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V2,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V3,
            rules = RuleOptions(drawThreeKeepTwo = true),
        )

    @Test
    fun savedFivePlayerMarketDefenseSeatKeepsItsProfileAfterTheBiddingUpgrade() =
        assertSavedMarketProfile(
            playerCount = 5,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V3,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V5,
            rules = RuleOptions(drawThreeKeepTwo = true),
        )

    @Test
    fun savedFivePlayerSingleCardSeatKeepsItsOriginalProfileAfterTheUpgrade() =
        assertSavedMarketProfile(
            playerCount = 5,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V2,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V4,
        )

    @Test
    fun savedFivePlayerSingleCardSeatKeepsItsProfileAfterTheBiddingUpgrade() =
        assertSavedMarketProfile(
            playerCount = 5,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V4,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_5_V6,
        )

    @Test
    fun savedSixPlayerMarketSeatKeepsItsOriginalProfileAfterTheUpgrade() =
        assertSavedMarketProfile(
            playerCount = 6,
            originalProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_6,
            upgradedProfile = ServerBotProfile.MARKET_CONTROL_RESPONSE_HARD_6_V2,
        )

    private fun assertSavedMarketProfile(
        playerCount: Int,
        originalProfile: ServerBotProfile,
        upgradedProfile: ServerBotProfile,
        rules: RuleOptions = RuleOptions(),
    ) {
        val original = OfferedProfile(profile = originalProfile)
        val stronger =
            OfferedProfile(
                assetSha256 = original.assetSha256,
                profile = upgradedProfile,
            )
        ProfileFixture(
                rules = rules,
                playerCount = playerCount,
                variantPolicies = listOf(original),
            )
            .use { fixture ->
                val store = fixture.service.store
                if (rules.drawThreeKeepTwo) {
                    fixture.returnHostOpeningCard()
                }
                store.update(fixture.game.gameId) { stored ->
                    GameDocuments.read(stored.id, GameDocuments.write(stored))
                }
                val reopened =
                    GameService(
                        store,
                        fixture.service.driver,
                        variantBotPolicies = listOf(stronger, original),
                    )

                val proposal = fixture.claim(reopened).observations.first().proposal

                assertThat(proposal?.profile).isEqualTo(original.profile.version)
                assertThat(proposal?.assetSha256).isEqualTo(original.assetSha256)
                assertThat(stronger.calls).isEmpty()
            }
    }

    @Test
    fun exactPilotSetupRetainsItsRegisteredCoordinatedPolicy() {
        val broad = OfferedProfile(profile = ServerBotProfile.BROAD_HARD_1)
        val continuation = OfferedProfile(profile = ServerBotProfile.CONTINUATION_HARD_1)
        ProfileFixture(broadPolicy = broad, variantPolicies = listOf(continuation)).use { fixture ->
            val proposal = fixture.claim().observations.single().proposal

            assertThat(proposal?.profile)
                .isEqualTo(ServerBotProfile.COORDINATED_83_SUPPORT_1.version)
            assertThat(broad.calls).isEmpty()
            assertThat(continuation.calls).isEmpty()
        }
    }

    @Test
    fun proposalUsesOnlyTheActingSeatsViewAndExistingSeed(): Unit =
        ProfileFixture().use { fixture ->
            val work = fixture.claim()
            val job = work.observations.single()
            val stored = fixture.service.store.read(fixture.game.gameId)

            assertThat(fixture.policy.calls.single())
                .isEqualTo(
                    ProfileInput(stored.state().viewForPlayer(job.seat), job.observation, job.seed)
                )
            assertThat(job.proposal)
                .isEqualTo(
                    BotPolicyProposal(
                        fixture.policy.profile.version,
                        fixture.policy.assetSha256,
                        job.observation.candidates.first().command,
                    )
                )
            assertThat(job.purchase).isNull()
            assertThat(job.card).isNull()
            assertThat(stored.pendingBids).isEmpty()
        }

    @Test
    fun proposalWireContainsOnlyIdentityAndTheCanonicalCommand(): Unit =
        ProfileFixture().use { fixture ->
            val job = fixture.claim().observations.single()

            val wire = json.readTree(json.writeValueAsBytes(job))["proposal"]

            assertThat(wire.fieldNames().asSequence().toSet())
                .containsExactly("profile", "assetSha256", "command")
        }

    @Test
    fun aDifferentOfferedCommandCannotReplaceTheServerProposal(): Unit =
        ProfileFixture().use { fixture ->
            val work = fixture.claim()
            val job = work.observations.single()
            val alternative =
                job.observation.candidates.first { it.command != job.proposal?.command }.command

            val failure = assertFailsWith<ServiceFailure> { fixture.submit(work, job, alternative) }

            assertThat(failure.code).isEqualTo("BOT_POLICY_COMMAND_MISMATCH")
            assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids).isEmpty()
        }

    @Test
    fun theExactProposalRetainsPrivateSubmissionAndIdempotency(): Unit =
        ProfileFixture().use { fixture ->
            val work = fixture.claim()
            val job = work.observations.single()
            val command =
                requireNotNull(job.proposal) { "The fixture requires its server proposal." }.command
            val operation = UUID.randomUUID().toString()
            fixture.submit(work, job, command, operation)
            val once = fixture.service.store.read(fixture.game.gameId)

            fixture.submit(work, job, command, operation)

            val twice = fixture.service.store.read(fixture.game.gameId)
            assertThat(twice.pendingBids).isEqualTo(once.pendingBids)
            assertThat(twice.submissionVersions).isEqualTo(once.submissionVersions)
            assertThat(twice.botRunner?.receipts?.count { it.operationId == operation })
                .isEqualTo(1)
            assertThat(twice.pendingBids.keys).containsExactly(job.seat)
        }

    @Test
    fun anUnavailableStoredServerProfileDoesNotFallBackToTheWorker(): Unit =
        ProfileFixture().use { fixture ->
            val legacyService = GameService(fixture.service.store, fixture.service.driver)

            val failure = assertFailsWith<ServiceFailure> { fixture.claim(legacyService) }

            assertThat(failure.code).isEqualTo("BOT_POLICY_UNAVAILABLE")
            assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids).isEmpty()
        }

    @Test
    fun existingLegacySeatsStayPlayableWithTheNewProfileAvailable(): Unit =
        ProfileFixture().use { fixture ->
            fixture.service.store.update(fixture.game.gameId) { game ->
                game.copy(
                    bots =
                        game.bots.mapValues { (_, bot) ->
                            bot.copy(policyVersion = BOT_POLICY_VERSION, policyAssetSha256 = null)
                        }
                )
            }
            val restored =
                GameDocuments.read(
                    fixture.game.gameId,
                    GameDocuments.write(fixture.service.store.read(fixture.game.gameId)),
                )
            val work = fixture.claim()
            val job = work.observations.single()
            fixture.submit(work, job, job.observation.candidates.first().command)

            assertThat(restored.bots.values.all { it.policyVersion == BOT_POLICY_VERSION }).isTrue()
            assertThat(job.proposal).isNull()
            assertThat(fixture.policy.calls).isEmpty()
            assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids.keys)
                .containsExactly(job.seat)
        }

    @Test
    fun aStoredProfileAndAssetBindingSurviveDocumentRoundTrip(): Unit =
        ProfileFixture().use { fixture ->
            val original = fixture.service.store.read(fixture.game.gameId)

            val restored = GameDocuments.read(fixture.game.gameId, GameDocuments.write(original))

            assertThat(restored.bots).isEqualTo(original.bots)
            assertThat(restored.bots.values.map { it.policyAssetSha256 })
                .containsExactlyElementsIn(List(3) { fixture.policy.assetSha256 })
        }

    @Test
    fun aDifferentAssetCannotReplaceASavedProfilesPolicy(): Unit =
        ProfileFixture().use { fixture ->
            val replacement = OfferedProfile("b".repeat(64))
            val changedService =
                GameService(
                    fixture.service.store,
                    fixture.service.driver,
                    serverBotPolicy = replacement,
                )

            val failure = assertFailsWith<ServiceFailure> { fixture.claim(changedService) }

            assertThat(failure.code).isEqualTo("BOT_POLICY_UNAVAILABLE")
            assertThat(replacement.calls).isEmpty()
        }

    @Test
    fun aGenericProfileRoundTripsAndContinuesWithItsExactAsset(): Unit =
        ProfileFixture(policyProfile = ServerBotProfile.COORDINATED_WIN_SUPPORT_1).use { fixture ->
            val original = fixture.service.store.read(fixture.game.gameId)
            val restored = GameDocuments.read(fixture.game.gameId, GameDocuments.write(original))
            fixture.service.store.update(fixture.game.gameId) { restored }
            val work = fixture.claim()
            val job = work.observations.single()
            fixture.submit(
                work,
                job,
                requireNotNull(job.proposal) { "The restored generic seat requires its proposal." }
                    .command,
            )

            assertThat(restored.bots).isEqualTo(original.bots)
            assertThat(job.proposal?.profile)
                .isEqualTo(ServerBotProfile.COORDINATED_WIN_SUPPORT_1.version)
            assertThat(job.proposal?.assetSha256).isEqualTo(fixture.policy.assetSha256)
            assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids.keys)
                .containsExactly(job.seat)
        }

    @Test
    fun aGenericProfileCannotSilentlyRebindToAnotherAsset(): Unit =
        ProfileFixture(policyProfile = ServerBotProfile.COORDINATED_WIN_SUPPORT_1).use { fixture ->
            val replacement =
                OfferedProfile("b".repeat(64), ServerBotProfile.COORDINATED_WIN_SUPPORT_1)
            val changedService =
                GameService(
                    fixture.service.store,
                    fixture.service.driver,
                    serverBotPolicy = replacement,
                )

            val failure = assertFailsWith<ServiceFailure> { fixture.claim(changedService) }

            assertThat(failure.code).isEqualTo("BOT_POLICY_UNAVAILABLE")
            assertThat(replacement.calls).isEmpty()
        }

    @Test
    fun aNonCreatorCannotObtainTheServerProposal(): Unit =
        ProfileFixture(humans = 2).use { fixture ->
            val second = GameAccess.SeatToken(fixture.game.links[1].path.substringAfter("token="))

            val failure =
                assertFailsWith<ServiceFailure> {
                    BotAutomation.control(
                        fixture.service,
                        fixture.game.gameId,
                        second,
                        "claim",
                        fixture.runnerId,
                        0,
                        now = 1000,
                    )
                }

            assertThat(failure.code).isEqualTo("BOT_CONTROL_FORBIDDEN")
            assertThat(fixture.policy.calls).isEmpty()
        }
}

private data class ProfileInput(val view: GameView, val observation: BotObservation, val seed: Int)

/**
 * Records constructed policy inputs; this fixture never loads scientific models or plays a game.
 */
private class OfferedProfile(
    override val assetSha256: String = "a".repeat(64),
    override val profile: ServerBotProfile = ServerBotProfile.COORDINATED_83_SUPPORT_1,
    private val quotedTokenAmount: Int? = null,
) : ServerBotPolicy {
    val calls = mutableListOf<ProfileInput>()
    override val tokenNeighborMixture: LocalTokenNeighborMixture?
        get() = quotedTokenAmount?.let {
            LocalTokenNeighborMixture(.25, 1, TokenNeighborAdmission.QUOTED_LEGAL_NEIGHBORS)
        }

    override fun choose(view: GameView, observation: BotObservation, seed: Int): String {
        calls += ProfileInput(view, observation, seed)
        return observation.candidates.first().command
    }

    override fun choose(
        view: GameView,
        observation: BotObservation,
        seed: Int,
        tokenQuote: TokenNeighborQuote,
    ): String {
        val original = choose(view, observation, seed)
        if (observation.decision != "buy-tokens" || quotedTokenAmount == null) return original
        return Command.BuyTokens(tokenQuote.quote(quotedTokenAmount).amount).toText()
    }
}

private class ProfileFixture(
    difficulty: BotDifficulty = BotDifficulty.HARD,
    rules: RuleOptions =
        RuleOptions(
            deckModification = true,
            initialCard = InitialCardRule.NO_CRUSADES,
            immediateMasterArtDiscard = true,
        ),
    humans: Int = 1,
    policyProfile: ServerBotProfile = ServerBotProfile.COORDINATED_83_SUPPORT_1,
    quotedTokenAmount: Int? = null,
    broadPolicy: ServerBotPolicy? = null,
    threePlayerPolicy: ServerBotPolicy? = null,
    playerCount: Int = 4,
    variantPolicies: List<ServerBotPolicy> = emptyList(),
) : AutoCloseable {
    private val directory = Files.createTempDirectory("aor-server-profile-")
    val policy = OfferedProfile(profile = policyProfile, quotedTokenAmount = quotedTokenAmount)
    val service =
        GameService(
            FileGameStore(directory),
            GameDriver(FixedRandom()),
            serverBotPolicy = policy,
            broadBotPolicy = broadPolicy,
            threePlayerBotPolicy = threePlayerPolicy,
            variantBotPolicies = variantPolicies,
        )
    val game =
        service.create(
            List(humans) { "Human $it" },
            rules = rules,
            bots = List(playerCount - humans) { AutomatedPlayerRequest("Bot $it", difficulty) },
        )
    val runnerId = UUID.randomUUID().toString()
    private val access = GameAccess.SeatToken(game.links.first().path.substringAfter("token="))

    fun returnHostOpeningCard() {
        val token = access.token
        val opening = service.get(game.gameId, token)
        service.submit(
            game.gameId,
            token,
            opening.revision,
            "return-card ${opening.game.hand.first().reference}",
        )
    }

    /** Complete only constructed setup decisions; no research policy or game world is evaluated. */
    fun prepareTokenWindow() {
        repeat(40) {
            if (service.store.read(game.gameId).state().stage == Stage.TOKEN_PURCHASE) return
            service.store.update(game.gameId) { current ->
                val state = current.state()
                val prompt =
                    requireNotNull(state.prompts().singleOrNull()) {
                        "Constructed setup must retain its next player decision."
                    }
                val actor =
                    when (prompt) {
                        is Prompt.SinglePlayer -> prompt.player
                        is Prompt.MultiPlayer -> prompt.players.first { it !in current.pendingBids }
                        else -> error("The fixture driver must resolve setup chance requests.")
                    }
                val command =
                    if (state.stage == Stage.BIDDING) {
                        "bid-capital 0"
                    } else {
                        state.legalChoices(actor).commands.first()
                    }
                service.driver.submit(current, actor, TextCodec.parseCommand(command))
            }
        }
        error("Constructed setup must reach its token window within40 decisions.")
    }

    fun claim(owner: GameService = service): BotWork =
        BotAutomation.control(owner, game.gameId, access, "claim", runnerId, 0, now = 1000)

    fun submit(
        work: BotWork,
        job: BotDecisionWork,
        command: String,
        operation: String = UUID.randomUUID().toString(),
    ): BotWork =
        BotAutomation.submit(
            service,
            game.gameId,
            access,
            runnerId,
            work.epoch,
            work.revision,
            job.submissionVersion,
            job.seat,
            job.decisionId,
            command,
            operation,
            now = 1100,
        )

    override fun close() {
        directory.toFile().deleteRecursively()
    }
}
