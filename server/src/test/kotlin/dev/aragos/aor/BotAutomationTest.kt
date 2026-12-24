package dev.aragos.aor

import com.fasterxml.jackson.databind.node.ObjectNode
import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.BOT_POLICY_VERSION
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.MARKET_BID_VERSION
import dev.aragos.aor.ai.MarketBidPolicy
import dev.aragos.aor.ai.PURCHASE_VERSION
import dev.aragos.aor.ai.QUALIFIED_OPENING_AND_PATRONAGE_VERSION
import dev.aragos.aor.ai.QualifiedPurchasePolicy
import dev.aragos.aor.ai.STRATEGY_VERSION
import dev.aragos.aor.ai.StrategyPolicy
import java.nio.file.Files
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import kotlin.test.Test
import kotlin.test.assertFailsWith
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

@RunWith(Parameterized::class)
class BotAutomationTest(private val postgres: Boolean) {
    companion object {
        @JvmStatic
        @Parameterized.Parameters(name = "postgres={0}")
        fun backends(): List<Array<Any>> = listOf(arrayOf<Any>(false), arrayOf<Any>(true))
    }

    @Test
    fun automatedSeatsHaveOrdinaryIdentityWithoutHumanCredentials() =
        AutomationFixture(postgres).use { fixture ->
            val stored = fixture.service.store.read(fixture.game.gameId)
            val snapshot = fixture.snapshot()

            assertThat(stored.header.players.map(Player::id))
                .containsExactly(PlayerId("p1"), PlayerId("p2"), PlayerId("p3"))
                .inOrder()
            assertThat(stored.credentials.keys).containsExactly(PlayerId("p1"))
            assertThat(fixture.game.links).hasSize(1)
            assertThat(snapshot.automation?.players?.map { it.difficulty })
                .containsExactly(BotDifficulty.NORMAL, BotDifficulty.HARD)
                .inOrder()
            assertThat(snapshot.automation?.canControl).isTrue()
        }

    @Test
    fun aBotCanReturnACardAndBidWhileTheHumanIsStillChoosingCards() =
        AutomationFixture(postgres, rules = RuleOptions(drawThreeKeepTwo = true)).use { fixture ->
            val opening = fixture.claim()
            val returnJob = opening.observations.single()
            assertThat(returnJob.observation.decision).isEqualTo("return-card")
            val bidding =
                fixture.submit(opening, returnJob, returnJob.observation.candidates.first().command)
            val bidJob = bidding.observations.single()
            assertThat(bidJob.seat).isEqualTo(returnJob.seat)
            assertThat(bidJob.observation.decision).isEqualTo("bid-capital")

            val afterBid = fixture.submit(bidding, bidJob, "bid-capital 4")

            assertThat(afterBid.revision).isEqualTo(bidding.revision)
            assertThat(afterBid.observations.single().observation.decision).isEqualTo("return-card")
            val human = fixture.snapshot()
            assertThat(human.game.hand).hasSize(3)
            assertThat(human.game.revealedBids).isEmpty()
            assertThat(human.submitted).containsExactly(bidJob.seat).inOrder()
        }

    @Test
    fun storedNovember20HardSeatCanResumeAndSubmitItsSealedBid() =
        resumeStoredCheckpoint("aor-hard-2026-11-20-1")

    @Test
    fun storedNovember21HardSeatCanResumeAndSubmitItsSealedBid() =
        resumeStoredCheckpoint("aor-hard-2026-11-21-1")

    @Test
    fun storedFourPlayerExpansionVersionCanResumeAndSubmitItsSealedBid() =
        resumeStoredCheckpoint("aor-hard-2026-11-22-1")

    @Test
    fun storedNovember22TransferSeatCanResumeAndSubmitItsSealedBid() =
        resumeStoredCheckpoint("aor-hard-2026-11-22-2")

    @Test
    fun storedPurchaseSeatCanResumeAndSubmitItsSealedBid() =
        resumeStoredCheckpoint(PURCHASE_VERSION)

    @Test
    fun storedStrategySeatCanResumeAndSubmitItsSealedBid() =
        resumeStoredCheckpoint(STRATEGY_VERSION)

    @Test
    fun strategyReceivesTheMarketAdjustedBidBeforeChoosingItsReplacement() =
        AutomationFixture(
                postgres,
                bots = 3,
                rules = RuleOptions(map = MapRule.EUROPEAN),
                version = null,
            )
            .use { fixture ->
                fixture.prepareTokenPurchase()
                val job = fixture.claim().observations.single()
                val state = fixture.service.store.read(fixture.game.gameId).state()
                val view = state.viewForDecision(job.seat)
                val market = MarketBidPolicy.responses(job.observation, view)
                val strategy =
                    StrategyPolicy.responses(job.observation, view, state.publiclyDiscardedCards)

                assertThat(job.policyVersion).isEqualTo(STRATEGY_VERSION)
                assertThat(market).isNotEmpty()
                assertThat(strategy).isNotEmpty()
                for (candidate in job.observation.candidates) {
                    val raw = candidate.command
                    val predecessor = market[raw] ?: raw
                    assertThat(job.commandResponses.orEmpty()[raw] ?: raw)
                        .isEqualTo(strategy[predecessor] ?: predecessor)
                }
            }

    @Test
    fun strategyUsesItsOwnPurchaseScorerOnAPreviouslyQualifiedSetup() =
        AutomationFixture(postgres, version = null).use { fixture ->
            fixture.prepareBotAdvance()
            val job = fixture.claim().observations.single()
            val state = fixture.service.store.read(fixture.game.gameId).state()
            val expected =
                StrategyPolicy.responses(
                    job.observation,
                    state.viewForDecision(job.seat),
                    state.publiclyDiscardedCards,
                )

            assertThat(job.policyVersion).isEqualTo(STRATEGY_VERSION)
            assertThat(expected).isNotEmpty()
            assertThat(job.commandResponses).isEqualTo(expected)
        }

    @Test
    fun strategySeatFallsBackToIncumbentPurchasesUnderHistoricalScoring() =
        AutomationFixture(postgres, version = STRATEGY_VERSION).use { fixture ->
            fixture.prepareBotAdvance()
            val job = fixture.claim().observations.single()
            val current = fixture.service.store.read(fixture.game.gameId).state()
            val state = current.copy(header = current.header.copy(eventRebuildBonusFromTurn = null))
            val view = state.viewForDecision(job.seat)
            val expected = QualifiedPurchasePolicy.responses(job.observation, view)

            val responses =
                ProjectedBotPolicy(STRATEGY_VERSION, state).responses(job.observation, view, null)

            assertThat(expected).isNotEmpty()
            assertThat(responses).isEqualTo(expected)
        }

    @Test
    fun storedPurchaseSeatKeepsQualifiedFourPlayerMarketBids() =
        AutomationFixture(
                postgres,
                bots = 3,
                rules = RuleOptions(map = MapRule.EUROPEAN),
                version = PURCHASE_VERSION,
            )
            .use { fixture ->
                fixture.prepareTokenPurchase()
                val job = fixture.claim().observations.single()
                val state = fixture.service.store.read(fixture.game.gameId).state()
                val expected =
                    MarketBidPolicy.responses(job.observation, state.viewForDecision(job.seat))

                assertThat(job.policyVersion).isEqualTo(PURCHASE_VERSION)
                assertThat(expected).isNotEmpty()
                assertThat(job.commandResponses).isEqualTo(expected)
            }

    @Test
    fun purchaseSeatProjectsResponsesFromTheActingSeatsLegalAdvanceOffers() =
        AutomationFixture(postgres, version = PURCHASE_VERSION).use { fixture ->
            fixture.prepareBotAdvance()
            val job = fixture.claim().observations.single()
            val state = fixture.service.store.read(fixture.game.gameId).state()
            val expected =
                QualifiedPurchasePolicy.responses(job.observation, state.viewForDecision(job.seat))

            assertThat(job.policyVersion).isEqualTo(PURCHASE_VERSION)
            assertThat(expected).isNotEmpty()
            assertThat(job.commandResponses).isEqualTo(expected)
        }

    @Test
    fun purchaseSeatUsesItsCheckpointWhenTheEffectiveSetupIsOutsideQualification() =
        AutomationFixture(
                postgres,
                rules = RuleOptions(map = MapRule.EUROPEAN),
                version = PURCHASE_VERSION,
            )
            .use { fixture ->
                fixture.prepareBotAdvance()
                val job = fixture.claim().observations.single()

                assertThat(job.observation.decision).isEqualTo("purchase-advances")
                assertThat(job.commandResponses).isNull()
            }

    @Test
    fun savedIncumbentRetainsItsOriginalPurchasesEvenInANewlyQualifiedSetup() =
        AutomationFixture(postgres, version = QUALIFIED_OPENING_AND_PATRONAGE_VERSION).use { fixture
            ->
            fixture.prepareBotAdvance()
            val job = fixture.claim().observations.single()

            assertThat(job.observation.decision).isEqualTo("purchase-advances")
            assertThat(job.commandResponses).isNull()
        }

    @Test
    fun marketBidControllerUsesItsCheckpointWhenTheEffectiveSetupIsOutsideQualification() =
        AutomationFixture(
                postgres,
                bots = 3,
                rules = RuleOptions(deckModification = true),
                version = MARKET_BID_VERSION,
            )
            .use { fixture ->
                fixture.prepareTokenPurchase()
                val job = fixture.claim().observations.single()
                val state = fixture.service.store.read(fixture.game.gameId).state()

                assertThat(
                        MarketBidPolicy.responses(job.observation, state.viewForDecision(job.seat))
                    )
                    .isNotEmpty()
                assertThat(job.commandResponses).isNull()
            }

    @Test
    fun savedFourPlayerCheckpointContinuesItsPartiallySubmittedTokenPurchase() =
        AutomationFixture(postgres, bots = 3, version = "aor-hard-2026-12-02-1").use { fixture ->
            fixture.prepareTokenPurchase()
            fixture.humanCommand("buy-tokens 5")
            val claimed = fixture.claim()
            val restarted = fixture.reopened()
            val work =
                BotAutomation.read(
                    restarted,
                    fixture.game.gameId,
                    fixture.access(),
                    fixture.runnerId,
                    claimed.epoch,
                    now = 1100,
                )
            val job = work.observations.single()

            BotAutomation.submit(
                restarted,
                fixture.game.gameId,
                fixture.access(),
                fixture.runnerId,
                work.epoch,
                work.revision,
                job.submissionVersion,
                job.seat,
                job.decisionId,
                "buy-tokens 4",
                UUID.randomUUID().toString(),
                now = 1200,
            )

            val continued = restarted.store.read(fixture.game.gameId)
            assertThat(job).isEqualTo(claimed.observations.single())
            assertThat(job.observation.decision).isEqualTo("buy-tokens")
            assertThat(job.commandResponses).isNull()
            assertThat(job.policyVersion).isEqualTo("aor-hard-2026-12-02-1")
            assertThat(continued.bots.values.map(AutomatedPlayer::policyVersion).distinct())
                .containsExactly(job.policyVersion)
            assertThat(continued.pendingBids).containsExactly(PlayerId("p1"), 5, job.seat, 4)
            assertThat(continued.revision).isEqualTo(work.revision)
        }

    private fun resumeStoredCheckpoint(version: String) {
        AutomationFixture(postgres, version = version).use { fixture ->
            val service = fixture.reopened()
            val gameId = fixture.game.gameId
            val work =
                BotAutomation.control(
                    service,
                    gameId,
                    fixture.access(),
                    "claim",
                    fixture.runnerId,
                    expectedEpoch = 0,
                    now = 1000,
                )
            val job = work.observations.first()
            BotAutomation.submit(
                service,
                gameId,
                fixture.access(),
                fixture.runnerId,
                work.epoch,
                work.revision,
                job.submissionVersion,
                job.seat,
                job.decisionId,
                "bid-capital 10",
                UUID.randomUUID().toString(),
                now = 1100,
            )

            val stored = fixture.reopened().store.read(gameId)
            assertThat(job.policyVersion).isEqualTo(version)
            assertThat(stored.bots[job.seat]?.policyVersion).isEqualTo(version)
            assertThat(stored.pendingBids.keys).contains(job.seat)
        }
    }

    @Test
    fun anotherHumanCannotReadAutomatedPrivateObservations() =
        AutomationFixture(postgres, humans = 2, bots = 1).use { fixture ->
            val failure =
                assertFailsWith<ServiceFailure> {
                    BotAutomation.control(
                        fixture.service,
                        fixture.game.gameId,
                        fixture.access(1),
                        "claim",
                        fixture.runnerId,
                        expectedEpoch = 0,
                        now = 1000,
                    )
                }

            assertThat(failure.code).isEqualTo("BOT_CONTROL_FORBIDDEN")
            assertThat(fixture.snapshot(1).automation?.canControl).isFalse()
        }

    @Test
    fun oneLeaseOwnsTheBotsAndExpiredOwnersAreFenced() =
        AutomationFixture(postgres).use { fixture ->
            val first = fixture.claim()
            val anotherRunner = UUID.randomUUID().toString()
            val busy =
                assertFailsWith<ServiceFailure> {
                    fixture.control("claim", first.epoch, anotherRunner, now = 2000)
                }
            assertThat(busy.code).isEqualTo("BOT_RUNNER_BUSY")

            val replacement = fixture.control("claim", first.epoch, anotherRunner, now = 32000)
            val stale =
                assertFailsWith<ServiceFailure> {
                    fixture.submit(first, first.observations.first(), "bid-capital 10", now = 32001)
                }

            assertThat(replacement.epoch).isGreaterThan(first.epoch)
            assertThat(stale.code).isEqualTo("BOT_STALE_EPOCH")
            assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids).isEmpty()
        }

    @Test
    fun competingBrowsersCanPublishOnlyOneInitialLease() =
        AutomationFixture(postgres).use { fixture ->
            val writers =
                listOf(fixture.service, if (postgres) fixture.reopened() else fixture.service)
            val start = CountDownLatch(1)
            val executor = Executors.newFixedThreadPool(2)
            try {
                val results = writers.map { writer ->
                    executor.submit(
                        Callable {
                            start.await()
                            runCatching {
                                BotAutomation.control(
                                    writer,
                                    fixture.game.gameId,
                                    fixture.access(),
                                    "claim",
                                    UUID.randomUUID().toString(),
                                    expectedEpoch = 0,
                                    now = 1000,
                                )
                            }
                        }
                    )
                }
                start.countDown()
                val completed = results.map { it.get() }

                assertThat(completed.count { it.isSuccess }).isEqualTo(1)
                assertThat(completed.count { it.exceptionOrNull() is ServiceFailure }).isEqualTo(1)
                assertThat(fixture.service.store.read(fixture.game.gameId).botRunner?.epoch)
                    .isEqualTo(1)
            } finally {
                executor.shutdownNow()
            }
        }

    @Test
    fun explicitResumeTransfersOwnershipAndFencesTheOldBrowser() =
        AutomationFixture(postgres).use { fixture ->
            val original = fixture.claim()
            val replacement =
                fixture.control("resume", original.epoch, UUID.randomUUID().toString())

            val stale =
                assertFailsWith<ServiceFailure> {
                    fixture.submit(original, original.observations.first(), "bid-capital 10")
                }

            assertThat(replacement.epoch).isGreaterThan(original.epoch)
            assertThat(stale.code).isEqualTo("BOT_STALE_EPOCH")
        }

    @Test
    fun acceptedSealedCommandHasDurableReceiptAndRetryDoesNotActAgain() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val job = work.observations.first()
            val operationId = UUID.randomUUID().toString()
            val accepted = fixture.submit(work, job, "bid-capital 10", operationId)
            val restarted = fixture.reopened()
            val retried =
                BotAutomation.submit(
                    restarted,
                    fixture.game.gameId,
                    fixture.access(),
                    fixture.runnerId,
                    work.epoch,
                    work.revision,
                    job.submissionVersion,
                    job.seat,
                    job.decisionId,
                    "bid-capital 10",
                    operationId,
                    now = 1100,
                )
            val stored = restarted.store.read(fixture.game.gameId)

            assertThat(retried.operationReceipts).contains(operationId)
            assertThat(retried.revision).isEqualTo(accepted.revision)
            assertThat(stored.pendingBids).containsExactly(job.seat, 10)
            assertThat(stored.submissionVersions[job.seat]).isNotNull()
            assertThat(stored.botRunner?.receipts).hasSize(1)
        }

    @Test
    fun operationIdentityCannotAuthorizeADifferentCommand() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val job = work.observations.first()
            val operationId = UUID.randomUUID().toString()
            fixture.submit(work, job, "bid-capital 10", operationId)

            val failure =
                assertFailsWith<ServiceFailure> {
                    fixture.submit(work, job, "bid-capital 11", operationId)
                }

            assertThat(failure.code).isEqualTo("OPERATION_ID_REUSED")
            assertThat(fixture.service.store.read(fixture.game.gameId).pendingBids[job.seat])
                .isEqualTo(10)
        }

    @Test
    fun hiddenHumanBidDoesNotChangeAnyBotObservation() =
        AutomationFixture(postgres).use { fixture ->
            val before = fixture.claim()
            fixture.humanCommand("bid-capital 37")

            val after =
                BotAutomation.read(
                    fixture.service,
                    fixture.game.gameId,
                    fixture.access(),
                    fixture.runnerId,
                    before.epoch,
                    now = 1100,
                )

            assertThat(after.observations).isEqualTo(before.observations)
        }

    @Test
    fun botPrivateSubmissionPreservesHumanReadValidator() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val humanRead = fixture.service.read(fixture.game.gameId, fixture.access(), null)
            fixture.submit(work, work.observations.first(), "bid-capital 10")
            val beforeReplacement =
                fixture.service.read(fixture.game.gameId, fixture.access(), null)
            val bot = work.observations.first().seat
            fixture.service.store.update(fixture.game.gameId) { current ->
                current.copy(pendingBids = current.pendingBids + (bot to 11))
            }

            val after =
                fixture.service.read(fixture.game.gameId, fixture.access(), beforeReplacement.etag)

            assertThat(humanRead.snapshot?.pendingBid).isNull()
            assertThat(after.etag).isEqualTo(beforeReplacement.etag)
            assertThat(after.snapshot).isNull()
        }

    @Test
    fun pausingInvalidatesTheHumanReadValidator() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val before = fixture.service.read(fixture.game.gameId, fixture.access(), null)

            fixture.control("pause", work.epoch)
            val after = fixture.service.read(fixture.game.gameId, fixture.access(), before.etag)

            assertThat(after.etag).isNotEqualTo(before.etag)
            assertThat(after.snapshot?.automation?.paused).isTrue()
        }

    @Test
    fun resumingInvalidatesThePausedHumanReadValidator() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val paused = fixture.control("pause", work.epoch)
            val before = fixture.service.read(fixture.game.gameId, fixture.access(), null)

            fixture.control("resume", paused.epoch)
            val after = fixture.service.read(fixture.game.gameId, fixture.access(), before.etag)

            assertThat(after.etag).isNotEqualTo(before.etag)
            assertThat(after.snapshot?.automation?.paused).isFalse()
        }

    @Test
    fun takeoverInvalidatesTheHumanReadValidatorWithoutAPublicRevisionChange() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val before = fixture.service.read(fixture.game.gameId, fixture.access(), null)

            val takeover = fixture.control("resume", work.epoch, UUID.randomUUID().toString())
            val after = fixture.service.read(fixture.game.gameId, fixture.access(), before.etag)

            assertThat(after.etag).isNotEqualTo(before.etag)
            assertThat(after.snapshot?.automation?.epoch).isEqualTo(takeover.epoch)
            assertThat(after.snapshot?.revision).isEqualTo(before.snapshot?.revision)
        }

    @Test
    fun renewingThePrivateLeasePreservesTheHumanReadValidator() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val before = fixture.service.read(fixture.game.gameId, fixture.access(), null)

            fixture.control("renew", work.epoch, now = 2000)
            val after = fixture.service.read(fixture.game.gameId, fixture.access(), before.etag)

            assertThat(after.etag).isEqualTo(before.etag)
            assertThat(after.snapshot).isNull()
        }

    @Test
    fun pausingCancelsOutstandingWorkAndRequiresExplicitResume() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val paused = fixture.control("pause", work.epoch)
            val claimed = fixture.control("claim", paused.epoch)
            val stale =
                assertFailsWith<ServiceFailure> {
                    fixture.submit(work, work.observations.first(), "bid-capital 10")
                }

            assertThat(claimed.paused).isTrue()
            assertThat(claimed.observations).isEmpty()
            assertThat(stale.code).isEqualTo("BOT_STALE_EPOCH")
        }

    @Test
    fun resumeObtainsFreshDecisionWorkAfterPause() =
        AutomationFixture(postgres).use { fixture ->
            val paused = fixture.control("pause", fixture.claim().epoch)

            val resumed = fixture.control("resume", paused.epoch)

            assertThat(resumed.paused).isFalse()
            assertThat(resumed.epoch).isGreaterThan(paused.epoch)
            assertThat(resumed.observations).hasSize(1)
        }

    @Test
    fun regularUndoPreservesTheSavedGameAndRunner() =
        AutomationFixture(postgres, policy = UndoPolicy.REGULAR_TURN).use { fixture ->
            fixture.prepareHumanExpansion()
            val work = fixture.claim()
            val saved = GameDocuments.read(fixture.game.gameId, json.readTree(fixture.document()))
            val placement = fixture.placement()
            fixture.humanCommand(placement)

            val undone = fixture.humanCommand("undo")
            val restored = fixture.reopened().store.read(fixture.game.gameId)

            assertThat(undone.automation?.paused).isFalse()
            assertThat(restored.botRunner).isEqualTo(saved.botRunner)
            assertThat(restored.state()).isEqualTo(saved.state())
            assertThat(restored.revisions.take(saved.revisions.size)).isEqualTo(saved.revisions)
            assertThat(restored.bots).isEqualTo(saved.bots)
            assertThat(restored.credentials).isEqualTo(saved.credentials)
            assertThat(restored.pendingBids).isEqualTo(saved.pendingBids)
            assertThat(fixture.read(work.epoch).observations).isEmpty()
        }

    @Test
    fun regularUndoAllowsTheSameBrowserToSubmitTheNextBotDecision() =
        AutomationFixture(postgres, policy = UndoPolicy.REGULAR_TURN).use { fixture ->
            fixture.prepareHumanExpansion()
            val work = fixture.claim()
            fixture.humanCommand(fixture.placement())
            fixture.humanCommand("undo")
            fixture.humanCommand("pass")
            val fresh = fixture.read(work.epoch)
            val job = fresh.observations.first()
            val command =
                checkNotNull(job.observation) { "Legacy work requires an observation." }
                    .candidates
                    .first()
                    .command

            val accepted = fixture.submit(fresh, job, command)

            assertThat(accepted.paused).isFalse()
            assertThat(accepted.epoch).isEqualTo(work.epoch)
            assertThat(accepted.operationReceipts).hasSize(1)
        }

    @Test
    fun regularHistoryEditPreservesTheRunner() =
        AutomationFixture(postgres, policy = UndoPolicy.REGULAR_TURN).use { fixture ->
            fixture.prepareHumanExpansion()
            fixture.claim()
            val before = fixture.service.store.read(fixture.game.gameId).botRunner
            val placement = fixture.placement()
            val replacement = fixture.placement(tokens = 2)
            val placed = fixture.humanCommand(placement)

            val edited =
                fixture.service.editHistory(
                    fixture.game.gameId,
                    fixture.access(),
                    placed.revision,
                    placed.undo.actions.last().entry,
                    listOf(replacement),
                )

            assertThat(edited.automation?.paused).isFalse()
            assertThat(fixture.service.store.read(fixture.game.gameId).botRunner).isEqualTo(before)
        }

    @Test
    fun regularUndoPreservesAnExplicitPause() =
        AutomationFixture(postgres, policy = UndoPolicy.REGULAR_TURN).use { fixture ->
            fixture.prepareHumanExpansion()
            fixture.control("pause", fixture.claim().epoch)
            val before = fixture.service.store.read(fixture.game.gameId).botRunner
            fixture.humanCommand(fixture.placement())

            val undone = fixture.humanCommand("undo")

            assertThat(undone.automation?.paused).isTrue()
            assertThat(fixture.service.store.read(fixture.game.gameId).botRunner).isEqualTo(before)
        }

    @Test
    fun rewindPausesBotsAndFencesThePreviousBrowser() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareFirstTurn()
            val work = fixture.claim()
            val target =
                checkNotNull(fixture.snapshot().undo.latestTarget) {
                    "A complete token-purchase batch must provide a rewind destination."
                }

            val rewound = fixture.humanCommand("undo ${target.entryCount}")
            val stale =
                assertFailsWith<ServiceFailure> {
                    BotAutomation.read(
                        fixture.service,
                        fixture.game.gameId,
                        fixture.access(),
                        fixture.runnerId,
                        work.epoch,
                        now = 1100,
                    )
                }

            assertThat(rewound.automation?.paused).isTrue()
            assertThat(rewound.automation?.epoch).isGreaterThan(work.epoch)
            assertThat(stale.code).isEqualTo("BOT_STALE_EPOCH")
        }

    @Test
    fun rejectedCommandDoesNotConsumeReceiptOrAdvanceState() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val before = fixture.document()

            assertFailsWith<RuleViolation> {
                fixture.submit(work, work.observations.first(), "bid-capital 999")
            }

            assertThat(fixture.document()).isEqualTo(before)
        }

    @Test
    fun botCannotSubmitForTheHumanSeat() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val fake = work.observations.first().copy(seat = PlayerId("p1"))

            val failure =
                assertFailsWith<ServiceFailure> {
                    fixture.submit(work, fake, "bid-capital 10")
                }

            assertThat(failure.code).isEqualTo("BOT_DECISION_CHANGED")
        }

    @Test
    fun creatorAbandonmentRecordsEveryBotsSeparateAgreement() =
        AutomationFixture(postgres).use { fixture ->
            fixture.claim()

            val abandoned =
                fixture.service.abandonment(
                    fixture.game.gameId,
                    fixture.access(),
                    fixture.snapshot().revision,
                    UUID.randomUUID().toString(),
                    AbandonmentOperation.PROPOSE,
                    null,
                )
            val stored = fixture.service.store.read(fixture.game.gameId)

            assertThat(abandoned.status).isEqualTo(GameStatus.ABANDONED)
            assertThat(stored.revisions.takeLast(3).map(Revision::author))
                .containsExactly(PlayerId("p1"), PlayerId("p2"), PlayerId("p3"))
                .inOrder()
            assertThat(stored.botRunner?.paused).isTrue()
            assertThat(stored.botRunner?.runnerId).isNull()
        }

    @Test
    fun anotherHumansProposalDoesNotAgreeForBotsBeforeCreatorAgrees() =
        AutomationFixture(postgres, humans = 2, bots = 1).use { fixture ->
            val proposed =
                fixture.service.abandonment(
                    fixture.game.gameId,
                    fixture.access(1),
                    fixture.snapshot().revision,
                    UUID.randomUUID().toString(),
                    AbandonmentOperation.PROPOSE,
                    null,
                )

            assertThat(proposed.abandonment?.agreed).containsExactly(PlayerId("p2"))
            assertThat(proposed.status).isEqualTo(GameStatus.ACTIVE)
        }

    @Test
    fun creatorAgreementToAnotherHumansProposalAlsoAgreesForBots() =
        AutomationFixture(postgres, humans = 2, bots = 1).use { fixture ->
            val proposed =
                fixture.service.abandonment(
                    fixture.game.gameId,
                    fixture.access(1),
                    fixture.snapshot().revision,
                    UUID.randomUUID().toString(),
                    AbandonmentOperation.PROPOSE,
                    null,
                )

            val accepted =
                fixture.service.abandonment(
                    fixture.game.gameId,
                    fixture.access(),
                    proposed.revision,
                    UUID.randomUUID().toString(),
                    AbandonmentOperation.AGREE,
                    checkNotNull(proposed.abandonment).requestId.toString(),
                )

            assertThat(accepted.status).isEqualTo(GameStatus.ABANDONED)
        }

    @Test
    fun anAutomatedGameAbandonsWhenItsLastHumanEntersChaos() =
        AutomationFixture(postgres, humans = 2, bots = 1).use { fixture ->
            val actor = fixture.prepareHumanChaos(humansAlreadyInChaos = 1)
            val active = fixture.claim()
            val human = fixture.game.links.indexOfFirst { it.id == actor }
            val proposal =
                fixture.service.abandonment(
                    fixture.game.gameId,
                    fixture.access(human),
                    active.revision,
                    UUID.randomUUID().toString(),
                    AbandonmentOperation.PROPOSE,
                    null,
                )

            val ended = fixture.humanCommand("stabilize misery", human)

            assertThat(ended.status).isEqualTo(GameStatus.ABANDONED)
            assertThat(ended.game.stage).isNotEqualTo(Stage.FINISHED)
            assertThat(ended.prompt).isNull()
            assertThat(ended.abandonment).isNull()
            val restored = fixture.reopened().store.read(fixture.game.gameId)
            assertThat(restored.status).isEqualTo(GameStatus.ABANDONED)
            assertThat(restored.revisions.takeLast(2).map(Revision::command))
                .containsExactly("stabilize misery", ABANDON_FOR_CHAOS)
                .inOrder()
            assertThat(restored.revision).isEqualTo(proposal.revision + 2)
            assertThat(restored.botRunner?.paused).isTrue()
            assertThat(restored.botRunner?.runnerId).isNull()
            assertThat(restored.botRunner?.epoch).isGreaterThan(active.epoch)
        }

    @Test
    fun losingOneHumanToChaosLeavesTheGameActiveForTheOtherHuman() =
        AutomationFixture(postgres, humans = 2, bots = 1).use { fixture ->
            val actor = fixture.prepareHumanChaos(humansAlreadyInChaos = 0)
            val human = fixture.game.links.indexOfFirst { it.id == actor }

            val continued = fixture.humanCommand("stabilize misery", human)

            assertThat(continued.status).isEqualTo(GameStatus.ACTIVE)
            assertThat(continued.game.players.single { it.id == actor }.misery)
                .isEqualTo(MiseryStep.CHAOS)
            assertThat(continued.automation?.canControl).isTrue()
        }

    @Test
    fun anOlderGameWithOnlyBotsRemainingClosesBeforeTheRunnerGetsWork() =
        AutomationFixture(postgres).use { fixture ->
            val actor = fixture.prepareHumanChaos(humansAlreadyInChaos = 0)
            val legacy =
                fixture.service.store.update(fixture.game.gameId) { current ->
                    val ended = fixture.service.driver.submit(current, actor, "stabilize misery")
                    // Simulate a save written before the automatic closure existed.
                    current.copy(revisions = ended.revisions.dropLast(1))
                }
            val service = fixture.reopened()

            val work =
                BotAutomation.control(
                    service,
                    fixture.game.gameId,
                    fixture.access(),
                    "claim",
                    fixture.runnerId,
                    expectedEpoch = 0,
                    now = 1000,
                )

            assertThat(work.revision).isEqualTo(legacy.revision + 1)
            assertThat(work.paused).isTrue()
            assertThat(work.observations).isEmpty()
            val closed = service.store.read(fixture.game.gameId)
            assertThat(closed.status).isEqualTo(GameStatus.ABANDONED)
            assertThat(closed.effectiveEntries()).isEqualTo(legacy.effectiveEntries())
            assertThat(closed.state()).isEqualTo(legacy.state())
        }

    @Test
    fun creatorCanReviewBotBidsAfterAHumanClosesThePhase(): Unit =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val firstBid = fixture.submit(work, work.observations.single(), "bid-capital 2")
            val secondBid =
                fixture.submit(firstBid, firstBid.observations.single(), "bid-capital 3")
            assertThat(secondBid.paused).isFalse()
            assertThat(fixture.snapshot().events.map(HistoryEventView::kind))
                .doesNotContain(HistoryEventKind.BID_CAPITAL)

            val revealed = fixture.humanCommand("bid-capital 4")

            val reopened = fixture.reopened().get(fixture.game.gameId, fixture.access())
            assertThat(reopened.automation).isEqualTo(revealed.automation)
            assertThat(revealed.automation?.pausedAfterPhase).isEqualTo(Stage.BIDDING)
            assertThat(revealed.events.filter { it.kind == HistoryEventKind.BID_CAPITAL })
                .hasSize(3)
            assertThat(revealed.prompt?.players).containsExactly(PlayerId("p1"))
        }

    @Test
    fun aHumanMoveResumesAReviewPauseWithoutClaimingTheLease() =
        AutomationFixture(postgres, pauseAfterPhase = true).use { fixture ->
            val paused = fixture.revealBidsAsHuman()
            val command = paused.legalChoices.commands.first { it.startsWith("choose-capital ") }

            val next = fixture.humanCommand(command)

            assertThat(next.automation?.paused).isFalse()
            assertThat(next.automation?.pausedAfterPhase).isNull()
            assertThat(next.automation?.pauseAfterPhase).isTrue()
            val runner = fixture.service.store.read(fixture.game.gameId).botRunner
            assertThat(runner?.runnerId).isNull()
        }

    @Test
    fun disablingReviewsResumesAnExistingReviewPause() =
        AutomationFixture(postgres, pauseAfterPhase = true).use { fixture ->
            val paused =
                checkNotNull(fixture.revealBidsAsHuman().automation) {
                    "The fixture needs a reviewed capital bid."
                }

            val resumed = fixture.setPhasePause(enabled = false, expectedEpoch = paused.epoch)

            assertThat(resumed.paused).isFalse()
            assertThat(fixture.snapshot().automation?.pausedAfterPhase).isNull()
            assertThat(fixture.snapshot().automation?.pauseAfterPhase).isFalse()
        }

    @Test
    fun aBotCanAnswerAHumanOfferDuringCardPlayReview() =
        AutomationFixture(postgres).use { fixture ->
            val review = fixture.reviewFirstCardPlayer(tokens = listOf(2, 3, 1))
            val proposal =
                AgreementRequest(
                    operationId = UUID.randomUUID(),
                    expectedRevision = review.revision,
                    operation = AgreementOperation.PROPOSE_PAYOUT,
                    target = PlayerId("p2"),
                    size = PayoutSize.MEDIUM,
                )
            fixture.service.writeAgreement(fixture.game.gameId, fixture.access(), proposal)
            val work = fixture.control("claim", review.epoch, now = System.currentTimeMillis())
            val seat = work.agreementSeats.single()
            val reply =
                checkNotNull(
                    BotAgreementDecisions.negotiate(seat, UUID.randomUUID(), work.revision)
                ) {
                    "The remaining bot must answer the human's offer."
                }

            val answered =
                AgreementService.botWrite(
                    fixture.service,
                    fixture.game.gameId,
                    fixture.access(),
                    seat.seat,
                    fixture.runnerId,
                    work.epoch,
                    reply.copy(expectedAgreementVersion = work.agreementVersion),
                )

            assertThat(answered.paused).isTrue()
            assertThat(answered.observations).isEmpty()
            assertThat(answered.revision).isEqualTo(review.revision)
            val snapshot = fixture.reopened().get(fixture.game.gameId, fixture.access())
            assertThat(snapshot.prompt?.players).containsExactly(PlayerId("p1"))
            assertThat(snapshot.automation?.pausedAfterPhase).isEqualTo(Stage.PLAY_CARDS)
            assertThat(snapshot.agreementVersion).isEqualTo(answered.agreementVersion)
            assertThat(snapshot.agreements.offers.single().responses.single().player)
                .isEqualTo(PlayerId("p2"))
        }

    @Test
    fun aReviewLeaseCanRenewButCannotPlayTheNextBotsCards() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareFirstTurn()
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val review = fixture.finishBotCardPlay(work)
            val claimed = fixture.control("claim", review.epoch)
            val renewed = fixture.control("renew", claimed.epoch, now = 2000)

            val failure =
                assertFailsWith<ServiceFailure> {
                    fixture.submit(renewed, work.observations.single(), "pass", now = 2100)
                }

            assertThat(review.agreementSeats).isEmpty()
            assertThat(renewed.leaseUntil).isGreaterThan(claimed.leaseUntil)
            assertThat(renewed.agreementSeats.single().playing).isFalse()
            assertThat(renewed.observations).isEmpty()
            assertThat(failure.code).isEqualTo("BOT_PAUSED")
        }

    @Test
    fun aReviewLeaseFencesOtherReaders() =
        AutomationFixture(postgres).use { fixture ->
            val review = fixture.reviewFirstCardPlayer(tokens = listOf(3, 2, 1))
            val claimed = fixture.control("claim", review.epoch)

            val failure =
                assertFailsWith<ServiceFailure> {
                    BotAutomation.read(
                        fixture.service,
                        fixture.game.gameId,
                        fixture.access(),
                        UUID.randomUUID().toString(),
                        claimed.epoch,
                        now = 1100,
                    )
                }

            assertThat(failure.code).isEqualTo("BOT_RUNNER_BUSY")
        }

    @Test
    fun aHumanPassRevokesTheReviewLease() =
        AutomationFixture(postgres).use { fixture ->
            val review = fixture.reviewFirstCardPlayer(tokens = listOf(2, 3, 1))
            val claimed = fixture.control("claim", review.epoch)

            val next = fixture.humanCommand("pass")

            assertThat(next.automation?.paused).isFalse()
            assertThat(next.automation?.epoch).isGreaterThan(claimed.epoch)
            assertThat(fixture.service.store.read(fixture.game.gameId).botRunner?.runnerId).isNull()
        }

    @Test
    fun aManualCardPlayPausePreventsNegotiation() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareFirstTurn()
            val paused = fixture.control("pause", fixture.claim().epoch)

            val claimed = fixture.control("claim", paused.epoch)

            assertThat(claimed.paused).isTrue()
            assertThat(claimed.leaseUntil).isEqualTo(0L)
            assertThat(claimed.agreementSeats).isEmpty()
        }

    @Test
    fun eachAutomatedCardPlayerPausesBeforeTheNextPlayerActs() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareFirstTurn()
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val firstPlayer = work.observations.single().seat

            val firstPause = fixture.finishBotCardPlay(work)

            val first = fixture.snapshot()
            assertThat(firstPause.paused).isTrue()
            assertThat(first.game.stage).isEqualTo(Stage.PLAY_CARDS)
            assertThat(first.automation?.pausedAfterPlayer).isEqualTo(firstPlayer)
            assertThat(
                    first.events.filter { it.kind == HistoryEventKind.PLAY_CARD }.map { it.actor }
                )
                .containsExactly(firstPlayer)

            val resumed = fixture.control("resume", firstPause.epoch)
            val secondPlayer = resumed.observations.single().seat
            fixture.finishBotCardPlay(resumed)

            val second = fixture.snapshot()
            assertThat(second.automation?.pausedAfterPhase).isEqualTo(Stage.PLAY_CARDS)
            assertThat(second.automation?.pausedAfterPlayer).isEqualTo(secondPlayer)
            assertThat(second.game.stage).isEqualTo(Stage.PLAY_CARDS)
            assertThat(
                    second.events.filter { it.kind == HistoryEventKind.PLAY_CARD }.map { it.actor }
                )
                .containsExactly(firstPlayer, secondPlayer)
                .inOrder()
        }

    @Test
    fun lastAutomatedExpanderPausesBeforeTheBonusDrawAndResumesAfterReload() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareLastBotExpansion()
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val job = work.observations.single()
            val view =
                fixture.service.store.read(fixture.game.gameId).state().viewForPlayer(job.seat)
            val marker =
                view.expansionOffers.first { offer ->
                    offer.primaryAction == ExpansionAction.PLACE &&
                        offer.establishesMarker &&
                        offer.blockers.isEmpty()
                }
            val placed =
                fixture.submit(work, job, "place ${marker.requiredTokens} ${marker.destination}")

            val ended = fixture.submit(placed, placed.observations.single(), "pass")

            val reopened = fixture.reopened()
            val held = reopened.get(fixture.game.gameId, fixture.access())
            assertThat(ended.paused).isTrue()
            assertThat(held.automation?.pausedAfterPhase).isEqualTo(Stage.EXPANSION)
            assertThat(held.events.none { it.drawReason == CardDrawReason.EXPANSION_BONUS })
                .isTrue()
            assertThat(reopened.store.read(fixture.game.gameId).phaseOutcomesDeferred).isTrue()

            BotAutomation.control(
                reopened,
                fixture.game.gameId,
                fixture.access(),
                "resume",
                fixture.runnerId,
                expectedEpoch = ended.epoch,
                now = 1200,
            )

            val resumed = reopened.get(fixture.game.gameId, fixture.access())
            assertThat(
                    resumed.events
                        .filter { it.drawReason == CardDrawReason.EXPANSION_BONUS }
                        .map(HistoryEventView::actor)
                )
                .containsExactly(job.seat)
            assertThat(resumed.automation?.paused).isFalse()
            assertThat(reopened.store.read(fixture.game.gameId).phaseOutcomesDeferred).isFalse()
        }

    @Test
    fun revealedTokenPurchasesPauseBeforeTheNextPhasesAutomaticDraws() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareTokenPurchase()
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val first = fixture.submit(work, work.observations.single(), "buy-tokens 2")
            fixture.submit(first, first.observations.single(), "buy-tokens 3")

            val held = fixture.humanCommand("buy-tokens 1")

            assertThat(held.automation?.pausedAfterPhase).isEqualTo(Stage.TOKEN_PURCHASE)
            assertThat(held.events.any { it.kind == HistoryEventKind.TOKEN_PURCHASES }).isTrue()
            assertThat(held.events.none { it.drawReason == CardDrawReason.TURN_DRAW }).isTrue()
            assertThat(fixture.service.store.read(fixture.game.gameId).phaseOutcomesDeferred)
                .isTrue()
        }

    @Test
    fun automatedTurnOrderChoicesRunThroughToTheDrawWithoutPausing() =
        AutomationFixture(postgres).use { fixture ->
            fixture.prepareTokenPurchase()
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val firstBid = fixture.submit(work, work.observations.single(), "buy-tokens 0")
            fixture.submit(firstBid, firstBid.observations.single(), "buy-tokens 0")
            val reveal = fixture.humanCommand("buy-tokens 0")
            val automation = checkNotNull(reveal.automation) { "The fixture must have automation." }
            assertThat(automation.pausedAfterPhase).isEqualTo(Stage.TOKEN_PURCHASE)
            val resumed = fixture.control("resume", automation.epoch)

            val firstTie =
                fixture.submit(resumed, resumed.observations.single(), "choose-turn-position 1")
            val secondTie =
                fixture.submit(firstTie, firstTie.observations.single(), "choose-turn-position 2")

            assertThat(firstTie.paused).isFalse()
            assertThat(secondTie.paused).isFalse()
            assertThat(
                    fixture.snapshot().events.count { it.drawReason == CardDrawReason.TURN_DRAW }
                )
                .isEqualTo(3)
        }

    @Test
    fun resumeClearsThePhaseReasonAndKeepsTheSetting() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            fixture.humanCommand("bid-capital 1")
            val firstBid = fixture.submit(work, work.observations.single(), "bid-capital 2")
            val operationId = UUID.randomUUID().toString()
            val revealed =
                fixture.submit(
                    firstBid,
                    firstBid.observations.single(),
                    "bid-capital 3",
                    operationId,
                )
            val reconciled = fixture.read(firstBid.epoch)
            assertThat(reconciled.paused).isTrue()
            assertThat(reconciled.observations).isEmpty()
            assertThat(reconciled.operationReceipts).contains(operationId)

            val resumed = fixture.control("resume", revealed.epoch)

            assertThat(resumed.paused).isFalse()
            assertThat(resumed.observations.single().seat).isEqualTo(PlayerId("p3"))
            assertThat(fixture.snapshot().automation?.pausedAfterPhase).isNull()
            assertThat(fixture.snapshot().automation?.pauseAfterPhase).isTrue()
        }

    @Test
    fun urbanAscendancyPurchaseAloneDoesNotPauseBots() =
        AutomationFixture(postgres).use { fixture ->
            val ready = fixture.prepareBotUrbanAscendancy()
            val work = fixture.setPhasePause(enabled = true, expectedEpoch = fixture.claim().epoch)
            val after = fixture.submit(work, work.observations.single(), "buy-card")

            assertThat(after.paused).isFalse()
            val snapshot = fixture.snapshot()
            assertThat(snapshot.game.stage).isNotEqualTo(Stage.BUY_CARD)
            assertThat(snapshot.events.last { it.kind == HistoryEventKind.BUY_CARD }.actor)
                .isEqualTo(ready)
        }

    @Test
    fun legacyBotRunnerDocumentsDefaultToContinuousPlay() =
        AutomationFixture(postgres).use { fixture ->
            val work = fixture.claim()
            val pending = fixture.submit(work, work.observations.single(), "bid-capital 2")
            val root = json.readTree(fixture.document()) as ObjectNode
            (root["botRunner"] as ObjectNode).remove(listOf("pauseAfterPhase", "pausedAfterPhase"))
            val restored = GameDocuments.read(fixture.game.gameId, root)

            val next =
                fixture.service.driver.submit(
                    restored,
                    pending.observations.single().seat,
                    "bid-capital 3",
                )
            val revealed = fixture.service.driver.submit(next, PlayerId("p1"), "bid-capital 4")

            assertThat(restored.pendingBids).containsExactly(PlayerId("p2"), 2)
            assertThat(revealed.state().stage).isEqualTo(Stage.CAPITAL_CHOICE)
            assertThat(revealed.botRunner?.paused).isFalse()
            assertThat(revealed.botRunner?.pauseAfterPhase).isFalse()
            assertThat(revealed.botRunner?.pausedAfterPhase).isNull()
        }

    @Test
    fun oldHumanOnlyDocumentsLoadReplayAndContinueWithoutBotFields() =
        AutomationFixture(postgres, humans = 3, bots = 0).use { fixture ->
            val root = json.readTree(fixture.document()) as ObjectNode
            root.remove(listOf("bots", "botRunner"))

            val restored = GameDocuments.read(fixture.game.gameId, root)
            val continued =
                fixture.service.driver.submit(restored, PlayerId("p1"), "bid-capital 12")

            assertThat(restored.bots).isEmpty()
            assertThat(restored.botRunner).isNull()
            assertThat(continued.pendingBids[PlayerId("p1")]).isEqualTo(12)
            assertThat(continued.state()).isEqualTo(restored.state())
        }
}

private class AutomationFixture(
    postgres: Boolean,
    humans: Int = 1,
    bots: Int = 2,
    pauseAfterPhase: Boolean = false,
    policy: UndoPolicy = UndoPolicy.LINEAR_GAME,
    version: String? = BOT_POLICY_VERSION,
    rules: RuleOptions = RuleOptions(),
) : AutoCloseable {
    private val directory = Files.createTempDirectory("aor-bot-test-")
    private val database = if (postgres) PostgresFixture() else null
    private val storage = database?.store ?: FileGameStore(directory)
    private val legacyCreation =
        object : ManagedGameStore by storage {
            override fun create(game: StoredGame) {
                if (version == null) return storage.create(game)
                val legacy =
                    game.bots.entries
                        .mapIndexed { index, (seat, bot) ->
                            seat to
                                bot.copy(
                                    difficulty =
                                        if (index == 0 && version == BOT_POLICY_VERSION)
                                            BotDifficulty.NORMAL
                                        else BotDifficulty.HARD,
                                    policyVersion = version,
                                )
                        }
                        .toMap()
                storage.create(game.copy(bots = legacy))
            }
        }
    val service = GameService(legacyCreation, GameDriver(FixedRandom()))
    val game =
        service.create(
            names = List(humans) { "Human ${it + 1}" },
            rules = rules,
            bots =
                List(bots) { index ->
                    AutomatedPlayerRequest("Automated ${index + 1}")
                },
            undoPolicy = policy,
            pauseAfterPhase = pauseAfterPhase,
        )
    val runnerId: String = UUID.randomUUID().toString()

    fun access(human: Int = 0): GameAccess =
        GameAccess.SeatToken(game.links[human].path.substringAfter("token="))

    fun snapshot(human: Int = 0): GameSnapshot = service.get(game.gameId, access(human))

    fun claim(): BotWork = control("claim", expectedEpoch = 0)

    fun read(epoch: Int): BotWork =
        BotAutomation.read(service, game.gameId, access(), runnerId, epoch, now = 1100)

    fun control(
        operation: String,
        expectedEpoch: Int,
        runner: String = runnerId,
        now: Long = 1000,
    ): BotWork =
        BotAutomation.control(service, game.gameId, access(), operation, runner, expectedEpoch, now)

    fun setPhasePause(enabled: Boolean, expectedEpoch: Int): BotWork =
        BotAutomation.control(
            service,
            game.gameId,
            access(),
            "set-phase-pause",
            runnerId,
            expectedEpoch,
            now = 1000,
            pauseAfterPhase = enabled,
        )

    fun submit(
        work: BotWork,
        job: BotDecisionWork,
        command: String,
        operationId: String = UUID.randomUUID().toString(),
        now: Long = 1100,
    ): BotWork =
        BotAutomation.submit(
            service,
            game.gameId,
            access(),
            runnerId,
            work.epoch,
            work.revision,
            job.submissionVersion,
            job.seat,
            job.decisionId,
            command,
            operationId,
            now,
        )

    fun revealBidsAsHuman(): GameSnapshot {
        val work = claim()
        val firstBid = submit(work, work.observations.single(), "bid-capital 2")
        submit(firstBid, firstBid.observations.single(), "bid-capital 3")
        return humanCommand("bid-capital 4")
    }

    fun humanCommand(command: String, human: Int = 0): GameSnapshot {
        val current = snapshot(human)
        return service.submit(
            game.gameId,
            access(human),
            current.revision,
            command,
            current.submissionVersion,
        )
    }

    fun document(): String = (service.store as ManagedGameStore).document(game.gameId)

    fun placement(tokens: Int = 1): String {
        val destination =
            snapshot()
                .game
                .expansionOffers
                .first { offer ->
                    offer.primaryAction == ExpansionAction.PLACE &&
                        ((offer.blockers.isEmpty() && offer.requiredTokens == tokens) ||
                            offer.partialPlacements.any { it.tokens == tokens })
                }
                .destination
        return "place $tokens $destination"
    }

    fun prepareHumanExpansion() = prepareDecision(PlayerId("p1"), "expand")

    fun prepareBotAdvance() = prepareDecision(PlayerId("p2"), "purchase-advances")

    private fun prepareDecision(player: PlayerId, choice: String) {
        prepareFirstTurn()
        service.store.update(game.gameId) { initial ->
            var current = initial
            repeat(100) {
                val state = current.state()
                val prompt = state.prompts().single() as Prompt.SinglePlayer
                if (prompt.player == player && prompt.choice == choice) return@update current
                val choices = state.legalChoices(prompt.player).commands
                val command =
                    when {
                        "stabilize cash" in choices -> "stabilize cash"
                        "pass" in choices -> "pass"
                        else -> choices.first()
                    }
                current = service.driver.submit(current, prompt.player, command)
            }
            error("The fixture must reach $player's $choice decision.")
        }
    }

    fun prepareTokenPurchase() {
        service.store.update(game.gameId) { initial ->
            val bids =
                initial.header.players.withIndex().fold(initial) { current, (index, player) ->
                    service.driver.submit(current, player.id, Command.BidCapital(3 - index))
                }
            initial.header.players.fold(bids) { current, _ ->
                val prompt = current.state().prompts().single() as Prompt.SinglePlayer
                service.driver.submit(
                    current,
                    prompt.player,
                    current.state().legalChoices(prompt.player).commands.first(),
                )
            }
        }
    }

    fun prepareFirstTurn(tokens: List<Int> = listOf(3, 2, 1)) {
        prepareTokenPurchase()
        service.store.update(game.gameId) { initial ->
            initial.header.players.zip(tokens).fold(initial) { current, (player, amount) ->
                service.driver.submit(current, player.id, Command.BuyTokens(amount))
            }
        }
    }

    /** Hoard cards and pay their stabilization cost in misery until the desired Chaos move. */
    fun prepareHumanChaos(humansAlreadyInChaos: Int): PlayerId {
        prepareFirstTurn()
        val ready =
            service.store.update(game.gameId) { initial ->
                var current = initial
                repeat(500) {
                    val state = current.state()
                    when (val prompt = state.prompts().single()) {
                        is Prompt.MultiPlayer -> {
                            current =
                                prompt.players.fold(current) { stored, seat ->
                                    service.driver.submit(
                                        stored,
                                        seat,
                                        "buy-tokens ${state.playerIds.indexOf(seat)}",
                                    )
                                }
                        }
                        is Prompt.SinglePlayer -> {
                            val human = prompt.player !in current.bots
                            val choices = state.legalChoices(prompt.player).commands
                            val command =
                                when {
                                    human && "stabilize misery" in choices -> "stabilize misery"
                                    "stabilize cash" in choices -> "stabilize cash"
                                    "stabilize misery" in choices -> "stabilize misery"
                                    human && "buy-card" in choices -> "buy-card"
                                    "pass" in choices -> "pass"
                                    else -> choices.first()
                                }
                            if (
                                human &&
                                    command == "stabilize misery" &&
                                    state.playerIds.count {
                                        it !in current.bots &&
                                            state.playerState(it).misery == MiseryStep.CHAOS
                                    } == humansAlreadyInChaos &&
                                    state
                                        .step(
                                            TextCodec.parseAction(
                                                command,
                                                state,
                                                actor = prompt.player,
                                            )
                                        )
                                        .playerState(prompt.player)
                                        .misery == MiseryStep.CHAOS
                            ) {
                                return@update current
                            }
                            current = service.driver.submit(current, prompt.player, command)
                        }
                        is Prompt.System -> error("The authority must resolve fixture outcomes.")
                    }
                }
                error("The fixture must reach the requested human's Chaos move.")
            }
        return (ready.state().prompts().single() as Prompt.SinglePlayer).player
    }

    fun prepareLastBotExpansion() {
        prepareFirstTurn(tokens = listOf(5, 12, 3))
        service.store.update(game.gameId) { initial ->
            var current = initial
            repeat(100) {
                val state = current.state()
                val prompt = state.prompts().single() as Prompt.SinglePlayer
                if (state.stage == Stage.EXPANSION && prompt.player == PlayerId("p2")) {
                    return@update current
                }
                val choices = state.legalChoices(prompt.player).commands
                val command =
                    when {
                        "stabilize cash" in choices -> "stabilize cash"
                        "stabilize misery" in choices -> "stabilize misery"
                        "pass" in choices -> "pass"
                        else -> choices.first()
                    }
                current = service.driver.submit(current, prompt.player, command)
            }
            error("The fixture must reach the last automated expansion activity.")
        }
    }

    fun reviewFirstCardPlayer(tokens: List<Int>): BotWork {
        prepareFirstTurn(tokens)
        val work = setPhasePause(enabled = true, expectedEpoch = claim().epoch)
        return finishBotCardPlay(work)
    }

    fun finishBotCardPlay(work: BotWork): BotWork {
        val job = work.observations.single()
        val state = service.store.read(game.gameId).state()
        val command =
            state.legalChoices(job.seat).commands.first { choice ->
                if (!choice.startsWith("play ")) false
                else {
                    val after = state.step(TextCodec.parseAction(choice, state, actor = job.seat))
                    after.flow.actor != job.seat || "pass" in after.legalChoices(job.seat).commands
                }
            }
        val played = submit(work, job, command)
        return if (played.paused) played else submit(played, played.observations.single(), "pass")
    }

    fun prepareBotUrbanAscendancy(): PlayerId {
        prepareFirstTurn()
        val bot = PlayerId("p2")
        val ready =
            service.store.update(game.gameId) { initial ->
                var current = initial
                repeat(100) {
                    val state = current.state()
                    when (val prompt = state.prompts().single()) {
                        is Prompt.MultiPlayer -> {
                            current =
                                prompt.players.fold(current) { game, player ->
                                    service.driver.submit(game, player, "buy-tokens 0")
                                }
                        }
                        is Prompt.SinglePlayer -> {
                            val actor = prompt.player
                            val choices = state.legalChoices(actor).commands
                            if (actor == bot && "buy-card" in choices) return@update current
                            val command =
                                when {
                                    actor == bot && "buy-advance V" in choices -> "buy-advance V"
                                    "stabilize cash" in choices -> "stabilize cash"
                                    "stabilize misery" in choices -> "stabilize misery"
                                    "pass" in choices -> "pass"
                                    else -> choices.first()
                                }
                            current = service.driver.submit(current, actor, command)
                        }
                        is Prompt.System ->
                            error("The authority must resolve outcomes before publishing a game.")
                    }
                }
                error("The fixture must reach the automated Urban Ascendancy purchase.")
            }
        return (ready.state().prompts().single() as Prompt.SinglePlayer).player
    }

    fun reopened(): GameService =
        database?.reopened() ?: createGameService(directory, FixedRandom())

    override fun close() {
        database?.close()
        directory.toFile().deleteRecursively()
    }
}
