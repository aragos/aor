package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.ai.BotObservations
import dev.aragos.aor.ai.STRATEGY_VERSION
import java.util.UUID
import kotlin.test.Test

class AgreementSessionTest {
    private val first = PlayerId("p1")
    private val second = PlayerId("p2")
    private val third = PlayerId("p3")

    @Test
    fun bothSeatsSettlePublicTradeTermsBeforeTheFirstOrdinaryAction() {
        val game = table()
        val discussion = AgreementSession()

        discussion.prepare(game, step = 12)

        assertThat(discussion.counts)
            .containsExactly("PROPOSE_PAYOUT", 1, "COUNTER", 1, "ACCEPT", 1, "AGREED_PAYOUT", 1)
        assertThat(discussion.promisedPlay(first)).isEqualTo("play first-stone commodity stone")
        assertThat(discussion.promisedPlay(second)).isNull()
    }

    @Test
    fun signedPayoutTakesPriorityOverTheStrategyCommodityChoice() {
        val game = table()
        lateinit var signed: BotAgreementSeat
        val observer =
            object : AgreementSession.Observer {
                override fun onNegotiation(work: BotAgreementSeat, request: AgreementRequest?) =
                    Unit

                override fun onPromisedPlay(work: BotAgreementSeat, command: String?) {
                    signed = work
                }
            }
        val session = AgreementSession(observer)
        session.prepare(game, step = 12)
        val promised = session.promisedPlay(first)
        val policy = ProjectedBotPolicy(STRATEGY_VERSION, game)
        val observation = BotObservations.from(game, first)
        val view = game.viewForDecision(first)
        val ordinary = policy.responses(observation, view, agreementSeat = null)

        val responses = policy.responses(observation, view, signed)

        assertThat(promised).isEqualTo("play first-stone commodity stone")
        assertThat(ordinary).isNotEmpty()
        assertThat(responses).isEmpty()
    }

    @Test
    fun identicalTrainingArmsProduceTheSamePublicDiscussionDigest() {
        val game = table()
        val firstArm = AgreementSession().apply { prepare(game, step = 9) }
        val secondArm = AgreementSession()

        secondArm.prepare(game, step = 9)

        assertThat(secondArm.discussionDigest).isEqualTo(firstArm.discussionDigest)
        assertThat(secondArm.discussionDigest).isNotEqualTo(AgreementSession().discussionDigest)
    }

    @Test
    fun oneExecutedPromiseReleasesTheRemainingMatchingCard() {
        val initial = table()
        val session = AgreementSession().apply { prepare(initial, step = 9) }
        val promised =
            checkNotNull(session.promisedPlay(first)) { "Fixture must produce a signed trade." }
        val action = TextCodec.parseAction(promised, initial, first)
        val after = initial.step(action)
        session.record(initial, action, after)

        session.prepare(after, step = 10)

        assertThat(after.playerState(first).hand.map(HandCard::reference))
            .containsExactly("other-stone")
        assertThat(session.promisedPlay(first)).isNull()
        assertThat(session.counts["PROMISED_PLAY"]).isEqualTo(1)
    }

    @Test
    fun returningToTheSameNegotiationDoesNotCountAnOfferAgain() {
        val game = table()
        val session = AgreementSession().apply { prepare(game, step = 9) }
        val counts = session.counts

        session.prepare(game, step = 9)

        assertThat(session.counts).isEqualTo(counts)
    }

    @Test
    fun consumingAShortageUpdatesNewOffersButKeepsTheOriginalQuote() {
        val initial =
            table()
                .copy(adjustments = mapOf(Commodity.STONE to listOf(CommodityAdjustment.SHORTAGE)))
        val request =
            AgreementRequest(
                operationId = UUID.randomUUID(),
                expectedRevision = 9,
                operation = AgreementOperation.PROPOSE_PAYOUT,
                target = second,
                size = PayoutSize.HIGH,
            )
        val posted =
            Agreements.update(
                AgreementState(),
                first,
                request,
                Agreements.window(initial, edit = 0),
            )

        val played = initial.step(TextCodec.parse("p1: play first-stone commodity stone"))
        val current = Agreements.window(played, edit = 0)
        val view = Agreements.view(posted, second, current, revision = 10)

        // Stone falls from four to one dollar. Wool still pays two.
        assertThat(view.offers.single().scale?.ranges)
            .containsExactly(
                PayoutSize.LOW,
                PayoutRange(2, 2),
                PayoutSize.HIGH,
                PayoutRange(4, 4),
            )
        assertThat(view.scale?.ranges)
            .containsExactly(
                PayoutSize.LOW,
                PayoutRange(1, 1),
                PayoutSize.HIGH,
                PayoutRange(2, 2),
            )
    }

    private fun table(): GameState {
        val players = listOf(Player(first, "One"), Player(second, "Two"), Player(third, "Three"))
        val capitals = listOf("venice", "genoa", "barcelona")
        val board =
            listOf("milan" to first, "rome" to second, "basque" to first, "toledo" to second).fold(
                BoardState()
            ) { board, (province, owner) ->
                board.placeMarker(ProvinceId(province), owner).board
            }
        return GameState(
            header = GameHeader(players, first),
            stage = Stage.PLAY_CARDS,
            turnNumber = 1,
            turnOrderSelection = TurnOrderSelection(players.map(Player::id)),
            flow = TurnFlow(actor = first, phaseStarted = true),
            board = board,
            players =
                players
                    .mapIndexed { index, player ->
                        val cards =
                            when (player.id) {
                                first ->
                                    listOf(
                                        HandCard("first-stone", CardData.definition("stone-1")),
                                        HandCard("other-stone", CardData.definition("stone-2")),
                                    )
                                second ->
                                    listOf(HandCard("return-wool", CardData.definition("wool-1")))
                                else -> emptyList()
                            }
                        player.id to PlayerState(player, hand = cards, capital = capitals[index])
                    }
                    .toMap(),
        )
    }
}
