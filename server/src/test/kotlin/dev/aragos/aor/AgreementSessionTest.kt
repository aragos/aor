package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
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
