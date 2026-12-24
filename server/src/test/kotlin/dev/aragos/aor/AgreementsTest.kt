package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import java.util.UUID
import kotlin.test.Test
import kotlin.test.assertFailsWith

class AgreementsTest {
    private val first = PlayerId("p1")
    private val second = PlayerId("p2")
    private val third = PlayerId("p3")
    private val driver = GameDriver(FixedRandom())

    @Test
    fun midrankKeepsTiedQuotesInOneBand() {
        val scale = PayoutScale.from(listOf(0, 2, 2, 2, 2, 12, 18, 30, 40, 50))

        assertThat(scale.ranges)
            .containsExactly(
                PayoutSize.LOW,
                PayoutRange(2, 2),
                PayoutSize.MEDIUM,
                PayoutRange(12, 18),
                PayoutSize.HIGH,
                PayoutRange(30, 50),
            )
    }

    @Test
    fun aUniformTableTreatsItsOnlyPositiveQuoteAsMedium() {
        val scale = PayoutScale.from(listOf(0, 12, 12))

        assertThat(scale.ranges).containsExactly(PayoutSize.MEDIUM, PayoutRange(12, 12))
        assertThat(scale.sizeOf(12)).isEqualTo(PayoutSize.MEDIUM)
        assertThat(scale.minimum(PayoutSize.LOW)).isNull()
        assertThat(scale.minimum(PayoutSize.HIGH)).isNull()
    }

    @Test
    fun aTableWithoutPositiveQuotesHasNoPayoutEndpoints() {
        val scale = PayoutScale.from(listOf(0, 0))

        assertThat(scale.ranges).isEmpty()
    }

    @Test
    fun frozenBandsExcludeGapsAndAmountsOutsideTheOriginalQuotes() {
        val scale = PayoutScale.from(listOf(18, 4, 5, 12, 30, 50))

        assertThat(scale.minimum(PayoutSize.LOW)).isEqualTo(4)
        assertThat(scale.sizeOf(3)).isNull()
        assertThat(scale.sizeOf(5)).isEqualTo(PayoutSize.LOW)
        assertThat(scale.sizeOf(6)).isNull()
        assertThat(scale.sizeOf(12)).isEqualTo(PayoutSize.MEDIUM)
        assertThat(scale.sizeOf(30)).isEqualTo(PayoutSize.HIGH)
        assertThat(scale.sizeOf(51)).isNull()
    }

    @Test
    fun publicCapitalHoldingsSetTheOpeningOfferRangeForEveryViewer() {
        val initial = cardPlay()

        val posted = Agreements.apply(initial, first, payout(initial))

        // Venice and Genoa produce Cloth and Barcelona produces Wine, all paying five.
        assertThat(Agreements.view(posted, null).offers.single().scale?.ranges)
            .containsExactly(PayoutSize.MEDIUM, PayoutRange(5, 5))
        assertThat(Agreements.view(posted, second).scale)
            .isEqualTo(Agreements.view(posted, null).scale)
    }

    @Test
    fun favorIsPublicToTheTargetAndBystandersWithoutRevealingAHand() {
        val initial = cardPlay()
        val proposal = payout(initial)
        val posted = Agreements.apply(initial, first, proposal)

        val view = Agreements.view(posted, null).offers.single()

        assertThat(view.proposer).isEqualTo(first)
        assertThat(view.target).isEqualTo(second)
        assertThat(view.size).isEqualTo(PayoutSize.HIGH)
        assertThat(view.pendingResponders).containsExactly(second)
        assertThat(view.scale).isEqualTo(Agreements.view(initial, null).scale)
        assertThat(view.agreed).isFalse()
        assertThat(view.operations).isEmpty()
    }

    @Test
    fun returnPayoutIsPublicButRequiresTheOriginalSendersConsent() {
        val initial = cardPlay()
        val offer = payout(initial)
        val posted = Agreements.apply(initial, first, offer)

        val countered = Agreements.apply(posted, second, counter(posted, offer))

        val public = Agreements.view(countered, null).offers.single()
        assertThat(public.returnSize).isEqualTo(PayoutSize.LOW)
        assertThat(public.pendingResponders).containsExactly(first)
        assertThat(public.agreed).isFalse()
        assertThat(public.signatories).isEmpty()
        assertThat(Agreements.view(countered, first).offers.single().operations)
            .containsExactly(AgreementOperation.ACCEPT, AgreementOperation.DECLINE)
        assertThat(Agreements.view(countered, second).offers.single().operations).isEmpty()
        assertThat(Agreements.view(countered, third).offers.single().operations).isEmpty()
    }

    @Test
    fun senderMayDisagreeWithReturnedTermsWithoutRecordingAnAgreement() {
        val initial = cardPlay()
        val offer = payout(initial)
        val posted = Agreements.apply(initial, first, offer)
        val countered = Agreements.apply(posted, second, counter(posted, offer))

        val declined =
            Agreements.apply(
                countered,
                first,
                accept(countered, offer).copy(operation = AgreementOperation.DECLINE),
            )

        val view = Agreements.view(declined, second).offers.single()
        assertThat(view.agreed).isFalse()
        assertThat(view.signatories).isEmpty()
        assertThat(view.returnSize).isEqualTo(PayoutSize.LOW)
        assertThat(view.pendingResponders).isEmpty()
        assertThat(view.responses.map(AgreementResponse::operation))
            .containsExactly(AgreementOperation.COUNTER, AgreementOperation.DECLINE)
            .inOrder()
        assertThat(view.operations).isEmpty()
    }

    @Test
    fun recipientCannotUnilaterallyAgreeToTheOriginalOffer() {
        val initial = cardPlay()
        val offer = payout(initial)
        val posted = Agreements.apply(initial, first, offer)
        val join =
            AgreementRequest(
                UUID.randomUUID(),
                posted.revision,
                AgreementOperation.JOIN,
                offerId = offer.operationId,
            )

        val failure = assertFailsWith<ServiceFailure> { Agreements.apply(posted, second, join) }

        assertThat(failure.code).isEqualTo("AGREEMENT_RESPONSE_UNAVAILABLE")
    }

    @Test
    fun independentPayoutOffersCanReachEveryOtherSeat() {
        val initial = cardPlay()
        val offer = payout(initial)
        val firstOffer = Agreements.apply(initial, first, offer)

        val twoOffers =
            Agreements.apply(
                firstOffer,
                first,
                offer.copy(operationId = UUID.randomUUID(), target = third),
            )

        val view = Agreements.view(twoOffers, first)
        assertThat(view.offers.map(AgreementOfferView::target)).containsExactly(second, third)
        assertThat(view.payoutTargets).isEmpty()
        assertThat(view.attackTargets.map(AgreementAttackTarget::target))
            .containsExactly(second, third)
        assertThat(Agreements.view(twoOffers, second).payoutTargets).containsExactly(first, third)
    }

    @Test
    fun theSameSenderCannotRepeatAnOfferToTheSameRecipient() {
        val initial = cardPlay()
        val offer = payout(initial)
        val posted = Agreements.apply(initial, first, offer)

        val failure =
            assertFailsWith<ServiceFailure> {
                Agreements.apply(
                    posted,
                    first,
                    offer.copy(operationId = UUID.randomUUID(), size = PayoutSize.LOW),
                )
            }

        assertThat(failure.code).isEqualTo("AGREEMENT_ALREADY_PROPOSED")
    }

    @Test
    fun automaticDeclineAlsoAnswersAnIncomingCounteroffer() {
        val initial = cardPlay()
        val offer = payout(initial)
        val posted = Agreements.apply(initial, first, offer)
        val optedOut = Agreements.apply(posted, first, optOut(posted))

        val countered = Agreements.apply(optedOut, second, counter(optedOut, offer))

        val public = Agreements.view(countered, null).offers.single()
        assertThat(public.responses.last())
            .isEqualTo(AgreementResponse(first, AgreementOperation.DECLINE, initial.revision))
        assertThat(public.agreed).isFalse()
    }

    @Test
    fun confirmedFavorRecordsBothSignaturesWithoutAnEngineRevision() {
        val game = cardPlay()
        val offer = payout(game)
        val proposed = Agreements.apply(game, first, offer)

        val countered = Agreements.apply(proposed, second, counter(proposed, offer))
        val signed = Agreements.apply(countered, first, accept(countered, offer))

        val publicOffer = Agreements.view(signed, null).offers.single()
        assertThat(publicOffer.agreed).isTrue()
        assertThat(publicOffer.signatories).containsExactly(first, second).inOrder()
        assertThat(signed.revisions).isEqualTo(game.revisions)
    }

    @Test
    fun playingCardsIsNotRequiredToKeepAnAgreementInPublicHistory() {
        val game = cardPlay()
        val proposal = payout(game)
        val posted = Agreements.apply(game, first, proposal)
        val countered = Agreements.apply(posted, second, counter(posted, proposal))
        val accepted = Agreements.apply(countered, first, accept(countered, proposal))

        val after =
            listOf(third, second, first).fold(accepted) { position, player ->
                driver.submit(position, player, "pass")
            }

        val view = Agreements.view(after, second)
        assertThat(view.windowId).isNull()
        assertThat(view.offers.single().agreed).isTrue()
        assertThat(view.offers.single().operations).isEmpty()
    }

    @Test
    fun targetOfAnAttackMayHaveFinishedTheirRound() {
        val game = driver.submit(cardPlay(), third, "pass")
        val proposal =
            AgreementRequest(
                UUID.randomUUID(),
                game.revision,
                AgreementOperation.PROPOSE_ATTACK,
                target = third,
                allies = 1,
            )

        val posted = Agreements.apply(game, first, proposal)

        assertThat(Agreements.view(posted, second).offers.single().operations)
            .containsExactly(AgreementOperation.JOIN, AgreementOperation.DECLINE)
    }

    @Test
    fun aFinishedSeatCannotStartANewAgreement() {
        val game = driver.submit(cardPlay(), third, "pass")

        val failure =
            assertFailsWith<ServiceFailure> {
                Agreements.apply(game, third, payout(game))
            }

        assertThat(failure.code).isEqualTo("AGREEMENT_WINDOW_UNAVAILABLE")
    }

    @Test
    fun aPreferenceDeclinesFutureInvitationsEvenWhenItsOwnerIsOffline() {
        val initial = cardPlay()
        val game = Agreements.apply(initial, second, optOut(initial))

        val posted = Agreements.apply(game, first, payout(game))

        val public = Agreements.view(posted, null)
        assertThat(public.alwaysDecline).isNull()
        assertThat(public.offers.single().responses)
            .containsExactly(AgreementResponse(second, AgreementOperation.DECLINE, posted.revision))
    }

    @Test
    fun enablingThePreferenceAlsoAnswersAnExistingInvitation() {
        val initial = cardPlay()
        val posted = Agreements.apply(initial, first, payout(initial))

        val optedOut = Agreements.apply(posted, second, optOut(posted))

        assertThat(Agreements.view(optedOut, second).offers.single().responses)
            .containsExactly(AgreementResponse(second, AgreementOperation.DECLINE, posted.revision))
    }

    @Test
    fun retryAfterTheRecipientCountersReturnsTheOriginalResultOnlyOnce() {
        val game = cardPlay()
        val offer = payout(game)
        val posted = Agreements.apply(game, first, offer)
        val joined = Agreements.apply(posted, second, counter(posted, offer))

        val retried = Agreements.apply(joined, first, offer)

        assertThat(retried).isSameInstanceAs(joined)
    }

    @Test
    fun aRewindWithinThePhaseKeepsTheProposalButInvalidatesItsInvitations() {
        val base = cardPlay()
        val proposed = Agreements.apply(base, first, payout(base))
        val passed = driver.submit(proposed, third, "pass")
        val rewind =
            Revision(
                id = passed.revision + 1,
                parent = passed.revision,
                author = first,
                command = "undo",
                entries = emptyList(),
                replaceFrom = proposed.effectiveEntries().size,
            )
        val restored = passed.copy(revisions = passed.revisions + rewind)

        val view = Agreements.view(restored, second)

        val old = view.offers.single()
        assertThat(old.windowId).isNotEqualTo(view.windowId)
        assertThat(old.operations).isEmpty()
    }

    @Test
    fun aCoalitionVolunteerCanWithdrawBeforeTheSecondAllySigns() {
        val offer = coalition(listOf(AgreementResponse(third, AgreementOperation.JOIN, 2)))

        val view = offer.view(third, listOf(third))

        assertThat(view.agreed).isFalse()
        assertThat(view.operations).containsExactly(AgreementOperation.WITHDRAW)
    }

    @Test
    fun twoAdditionalVolunteersReachTheSpecifiedThreshold() {
        val fourth = PlayerId("p4")
        val offer =
            coalition(
                listOf(
                    AgreementResponse(third, AgreementOperation.JOIN, 2),
                    AgreementResponse(fourth, AgreementOperation.JOIN, 3),
                )
            )

        val view = offer.view(third, listOf(third))

        assertThat(view.agreed).isTrue()
        assertThat(view.pendingResponders).isEmpty()
        assertThat(view.signatories).containsExactly(first, third, fourth).inOrder()
        assertThat(view.operations).isEmpty()
    }

    @Test
    fun aCoalitionStopsWaitingWhenTooFewVolunteersCanStillJoin() {
        val offer = coalition(emptyList())

        val view = offer.view(first, listOf(first, second, third))

        assertThat(view.pendingResponders).isEmpty()
    }

    @Test
    fun previousRevisionCannotRevealALaterNegotiationResponse() {
        val base = cardPlay()
        val offer = payout(base)
        val proposed = Agreements.apply(base, first, offer)
        val passed = driver.submit(proposed, third, "pass")
        val agreed = Agreements.apply(passed, second, counter(passed, offer))
        val historic = agreed.copy(revisions = base.revisions)

        val view = Agreements.view(historic, second, historical = true)

        assertThat(AgreementService.publicVersion(view)).isEqualTo(1)
        assertThat(view.offers.single().responses).isEmpty()
        assertThat(view.offers.single().agreed).isFalse()
        assertThat(view.offers.single().pendingResponders).isEmpty()
        assertThat(view.windowId).isNull()
        assertThat(view.alwaysDecline).isNull()
    }

    private fun coalition(responses: List<AgreementResponse>) =
        AgreementOffer(
            id = UUID.randomUUID(),
            revision = 1,
            windowId = "1/0",
            turn = 1,
            proposer = first,
            kind = AgreementKind.ATTACK,
            target = second,
            size = null,
            allies = 2,
            scale = null,
            responses = responses,
        )

    private fun payout(game: StoredGame): AgreementRequest =
        AgreementRequest(
            UUID.randomUUID(),
            game.revision,
            AgreementOperation.PROPOSE_PAYOUT,
            target = second,
            size = PayoutSize.HIGH,
        )

    private fun counter(game: StoredGame, offer: AgreementRequest): AgreementRequest =
        AgreementRequest(
            UUID.randomUUID(),
            game.revision,
            AgreementOperation.COUNTER,
            size = PayoutSize.LOW,
            offerId = offer.operationId,
        )

    private fun accept(game: StoredGame, offer: AgreementRequest): AgreementRequest =
        AgreementRequest(
            UUID.randomUUID(),
            game.revision,
            AgreementOperation.ACCEPT,
            offerId = offer.operationId,
        )

    private fun optOut(game: StoredGame): AgreementRequest =
        AgreementRequest(
            UUID.randomUUID(),
            game.revision,
            AgreementOperation.PREFERENCE,
            alwaysDecline = true,
        )

    /** Unequal token purchases make the card-play order third, second, first. */
    private fun cardPlay(): StoredGame {
        val header =
            GameHeader(
                listOf(Player(first, "One"), Player(second, "Two"), Player(third, "Three")),
                first,
            )
        val game = driver.create(UUID.randomUUID().toString(), header, emptyMap())
        return listOf(
                first to "bid-capital 3",
                second to "bid-capital 2",
                third to "bid-capital 1",
                first to "choose-capital venice",
                second to "choose-capital genoa",
                third to "choose-capital barcelona",
                first to "buy-tokens 9",
                second to "buy-tokens 5",
                third to "buy-tokens 1",
            )
            .fold(game) { current, (player, command) -> driver.submit(current, player, command) }
    }
}
