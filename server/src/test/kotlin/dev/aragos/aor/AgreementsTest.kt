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

        assertThat(scale).isEqualTo(PayoutScale(mediumFrom = 12, highFrom = 30))
    }

    @Test
    fun aUniformTableTreatsItsOnlyPositiveQuoteAsMedium() {
        val scale = PayoutScale.from(listOf(0, 12, 12))

        assertThat(scale.sizeOf(12)).isEqualTo(PayoutSize.MEDIUM)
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
        assertThat(view.scale).isEqualTo(Agreements.view(initial, null).scale)
        assertThat(view.agreed).isFalse()
        assertThat(view.operations).isEmpty()
    }

    @Test
    fun confirmedFavorRecordsBothSignaturesWithoutAnEngineRevision() {
        val game = cardPlay()
        val offer = payout(game)
        val proposed = Agreements.apply(game, first, offer)

        val signed = Agreements.apply(proposed, second, reply(proposed, offer))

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
        val accepted = Agreements.apply(posted, second, reply(posted, proposal))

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
    fun retryAfterAnotherSeatJoinsReturnsTheOriginalResultOnlyOnce() {
        val game = cardPlay()
        val offer = payout(game)
        val posted = Agreements.apply(game, first, offer)
        val joined = Agreements.apply(posted, second, reply(posted, offer))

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
        assertThat(view.signatories).containsExactly(first, third, fourth).inOrder()
        assertThat(view.operations).isEmpty()
    }

    @Test
    fun previousRevisionCannotRevealALaterNegotiationResponse() {
        val base = cardPlay()
        val offer = payout(base)
        val proposed = Agreements.apply(base, first, offer)
        val passed = driver.submit(proposed, third, "pass")
        val agreed = Agreements.apply(passed, second, reply(passed, offer))
        val historic = agreed.copy(revisions = base.revisions)

        val view = Agreements.view(historic, second, historical = true)

        assertThat(view.offers.single().responses).isEmpty()
        assertThat(view.offers.single().agreed).isFalse()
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

    private fun reply(game: StoredGame, offer: AgreementRequest): AgreementRequest =
        AgreementRequest(
            UUID.randomUUID(),
            game.revision,
            AgreementOperation.JOIN,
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
