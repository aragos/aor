package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import kotlin.test.Test
import kotlin.test.assertFailsWith

class OpeningSelectionTest {
    private val p1 = PlayerId("p1")

    @Test
    fun everySupportedOpeningFilterDealsThreeAndKeepsTwoBeforeBidding() {
        for (count in 3..6) {
            for (rule in InitialCardRule.entries) {
                for (modified in listOf(false, true)) {
                    val options =
                        RuleOptions(
                            initialCard = rule,
                            deckModification = modified,
                            drawThreeKeepTwo = true,
                        )
                    if (!options.supportsInitialDeal(count)) continue
                    val opening = opening(count, rule, modified)
                    assertThat(opening.state.players.values.map { it.hand.size })
                        .containsExactlyElementsIn(List(count) { 3 })
                    assertThat(opening.state.prompts())
                        .containsExactly(
                            Prompt.MultiPlayer(
                                opening.state.playerIds,
                                "return-card",
                                batchesActions = false,
                            )
                        )
                    val bidding = keepTwo(opening)
                    assertThat(bidding.state.stage).isEqualTo(Stage.BIDDING)
                    assertThat(bidding.state.players.values.map { it.hand.size })
                        .containsExactlyElementsIn(List(count) { 2 })
                    assertThat(
                            bidding.state.players.values.flatMap(PlayerState::hand).all {
                                rule.accepts(it.definition)
                            }
                        )
                        .isTrue()
                    assertThat(
                            bidding.state.deck +
                                bidding.state.players.values.flatMap(PlayerState::hand).map {
                                    it.definition.id
                                }
                        )
                        .containsExactlyElementsIn(bidding.state.rules.cardsForEpoch(Epoch.ONE))
                    assertThat(replay(bidding.state.header, bidding.lines)).isEqualTo(bidding.state)
                }
            }
        }
    }

    @Test
    fun returnedCardRequiresAnExactRecordedReshuffleWithoutBeingDiscarded() {
        val opening = opening()
        val card = opening.state.playerState(p1).hand.first()
        val returned = opening.state.step(TextCodec.parse("p1: return-card ${card.reference}"))
        val request = requireNotNull(returned.pendingShuffle()) { "A return requires a shuffle." }

        assertThat(request.purpose).isEqualTo(ShufflePurpose.SETUP_RETURN)
        assertThat(request.cards).contains(card.definition.id)
        assertThat(returned.playerState(p1).hand).hasSize(2)
        assertThat(returned.deckHistory.discarded).isEmpty()
        assertThat(returned.deckHistory.removed).isEmpty()
        assertThat(returned.publiclyDiscardedCards).isEmpty()
        val failure =
            assertFailsWith<RuleViolation> {
                returned.step(Entry.Shuffle(request.cards.drop(1)))
            }
        assertThat(failure.code).isEqualTo(ViolationCode.INVALID_OUTCOME)
        val shuffled = returned.step(Entry.Shuffle(request.cards.reversed()))
        assertThat(shuffled.deck).containsExactlyElementsIn(request.cards.reversed()).inOrder()
        assertThat(shuffled.pendingDraw()).isNull()
        assertThat(shuffled.stage).isEqualTo(Stage.SETUP_RETURN)
    }

    @Test
    fun aPlayerCannotReturnAnotherPlayersCard() {
        val opening = opening()
        val card = opening.state.playerState(p1).hand.first()
        val failure =
            assertFailsWith<RuleViolation> {
                opening.state.step(TextCodec.parse("p2: return-card ${card.reference}"))
            }
        assertThat(failure.code).isEqualTo(ViolationCode.INVALID_CARD_RETURN)
    }

    @Test
    fun cardReturnRejectsUnknownReferences() {
        val failure =
            assertFailsWith<RuleViolation> {
                opening().state.step(TextCodec.parse("p1: return-card unknown"))
            }
        assertThat(failure.code).isEqualTo(ViolationCode.INVALID_CARD_RETURN)
    }

    @Test
    fun capitalBidsCannotPrecedeOpeningChoices() {
        val failure =
            assertFailsWith<RuleViolation> {
                opening().state.step(TextCodec.parse("p1: bid-capital 0"))
            }
        assertThat(failure.code).isEqualTo(ViolationCode.WRONG_PHASE)
    }

    @Test
    fun parallelDealRequiresThreeEligibleCardsPerPlayer() {
        val unsupported =
            listOf(
                4 to
                    RuleOptions(
                        initialCard = InitialCardRule.COMMODITY_ONLY,
                        drawThreeKeepTwo = true,
                    ),
                5 to
                    RuleOptions(
                        initialCard = InitialCardRule.COMMODITY_ONLY,
                        deckModification = true,
                        drawThreeKeepTwo = true,
                    ),
                6 to RuleOptions(initialCard = InitialCardRule.NO_EVENTS, drawThreeKeepTwo = true),
            )
        for ((count, options) in unsupported) {
            val configured = Scenario.create(count).state.copy(rules = options)
            val failure =
                assertFailsWith<RuleViolation> {
                    configured.step(TextCodec.parse("p1: start"))
                }
            assertThat(failure.code).isEqualTo(ViolationCode.INSUFFICIENT_INITIAL_CARDS)
        }
    }

    @Test
    fun legacyCommodityOnlyGameCanContinueWithFivePlayers() {
        val current = Scenario.create(5)
        val legacy =
            current
                .copy(state = GameState(current.state.header.copy(parallelOpeningReturns = false)))
                .play(
                    "p1: set-option draw-three-keep-two enabled",
                    "p1: set-option initial-card commodity-only",
                    "p1: start",
                )
        assertThat(legacy.state.players.values.map { it.hand.size })
            .containsExactly(3, 0, 0, 0, 0)
            .inOrder()
        val bidding = keepTwo(legacy)
        val completed =
            bidding.play(
                "p1: bid-capital 5",
                "p2: bid-capital 4",
                "p3: bid-capital 3",
                "p4: bid-capital 2",
                "p5: bid-capital 1",
            )
        assertThat(completed.state.stage).isEqualTo(Stage.CAPITAL_CHOICE)
        assertThat(replay(completed.state.header, completed.lines)).isEqualTo(completed.state)
    }

    @Test
    fun aPlayerCanBidAfterReturningBeforeAnyOtherPlayerReturns() {
        val dealt = opening()
        val last = dealt.state.playerIds.last()
        val card = dealt.state.playerState(last).hand.first()
        val kept = dealt.play("$last: return-card ${card.reference}")
        assertThat(kept.state.legalChoices(last).commands).containsExactly("bid-capital")

        val bid = kept.play("$last: bid-capital 4")

        assertThat(bid.state.stage).isEqualTo(Stage.SETUP_RETURN)
        assertThat(bid.state.viewForPlayer(p1).revealedBids).isEmpty()
        assertThat(bid.state.playerState(p1).hand).hasSize(3)
        assertThat(bid.state.playerState(last).cash).isEqualTo(40)
        assertThat(replay(bid.state.header, bid.lines)).isEqualTo(bid.state)
    }

    @Test
    fun firstTurnDoesNotDrawAThirdCard() {
        val ordered = firstTurn()
        assertThat(ordered.state.stage).isEqualTo(Stage.PLAY_CARDS)
        assertThat(ordered.state.players.values.map { it.hand.size }).containsExactly(2, 2, 2)
        assertThat(ordered.lines.count { it.startsWith("!draw ") }).isEqualTo(9)
    }

    @Test
    fun secondTurnResumesOrdinaryDraws() {
        val completed = opening().complete()
        val turnTwoDraws =
            completed.lines
                .fold(GameState(completed.state.header) to 0) { (state, draws), line ->
                    val entry = TextCodec.parse(line)
                    val ordinaryDraw =
                        state.turnNumber == 2 &&
                            state.stage == Stage.DRAW_CARD &&
                            entry is GameOutcome.Draw
                    state.step(entry) to (draws + if (ordinaryDraw) 1 else 0)
                }
                .second
        assertThat(turnTwoDraws).isEqualTo(3)
        assertThat(replay(completed.state.header, completed.lines)).isEqualTo(completed.state)
        assertThat(completed.state.stage).isEqualTo(Stage.FINISHED)
    }

    @Test
    fun priorBidsRebuildFromRecordedCommandsWithoutRevealingCurrentSealedBids() {
        val completed = opening().complete()
        val states =
            completed.lines.runningFold(GameState(completed.state.header)) { state, line ->
                state.step(TextCodec.parse(line))
            }
        val opening = states.first { it.turnNumber == 2 && it.stage == Stage.TOKEN_PURCHASE }
        val seat = opening.playerIds.first()
        val current = opening.step(TextCodec.parse("$seat: buy-tokens 0"))

        assertThat(current.viewForDecision(opening.playerIds[1]).pastTokenPurchases)
            .containsExactly(opening.viewForDecision(seat).pastTokenPurchases.single())
        assertThat(current.viewForDecision(opening.playerIds[1]).revealedTokenPurchases).isEmpty()
        assertThat(opening.viewForDecision(seat).pastTokenPurchases.single().keys)
            .containsExactlyElementsIn(opening.playerIds)
    }

    private fun firstTurn(): Scenario =
        keepTwo(opening())
            .play(
                "p1: bid-capital 3",
                "p2: bid-capital 2",
                "p3: bid-capital 1",
                "p1: choose-capital venice",
                "p2: choose-capital genoa",
                "p3: choose-capital barcelona",
                "p1: buy-tokens 3",
                "p2: buy-tokens 2",
                "p3: buy-tokens 1",
            )

    private fun opening(
        count: Int = 3,
        rule: InitialCardRule = InitialCardRule.ANY,
        modified: Boolean = false,
    ): Scenario =
        Scenario.create(count)
            .play(
                "p1: set-option draw-three-keep-two enabled",
                "p1: set-option initial-card ${rule.commandValue}",
                "p1: set-option deck-modification ${if (modified) "enabled" else "disabled"}",
                "p1: start",
            )

    private fun keepTwo(opening: Scenario): Scenario =
        opening.state.playerIds.fold(opening) { current, id ->
            assertThat(current.state.stage).isEqualTo(Stage.SETUP_RETURN)
            assertThat(current.state.playerState(id).hand).hasSize(3)
            current.play("$id: return-card ${current.state.playerState(id).hand.first().reference}")
        }
}
