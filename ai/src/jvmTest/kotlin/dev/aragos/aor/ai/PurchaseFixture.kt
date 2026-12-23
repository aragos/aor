package dev.aragos.aor.ai

import dev.aragos.aor.BoardState
import dev.aragos.aor.CapitalData
import dev.aragos.aor.GameHeader
import dev.aragos.aor.GameState
import dev.aragos.aor.MiseryStep
import dev.aragos.aor.Player
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PlayerState
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.PurchaseStep
import dev.aragos.aor.Stage
import dev.aragos.aor.TurnFlow
import dev.aragos.aor.TurnOrderSelection

/** Live advance offers for a buyer with a capital, an expansion pool and no prior purchases. */
internal fun purchaseFixture(
    count: Int,
    cash: Int,
    misery: MiseryStep = MiseryStep.ZERO,
): GameState {
    val buyer = PlayerId("p1")
    val capitals = CapitalData.availableFor(count)
    val seats = capitals.indices.map { PlayerId("p${it + 1}") }
    val players = seats.map { Player(it, it.value) }
    val board =
        seats.zip(capitals).fold(BoardState()) { current, (id, capital) ->
            current.placeMarker(ProvinceId(capital), id).board
        }
    return GameState(
        header = GameHeader(players, buyer),
        stage = Stage.PURCHASE,
        turnNumber = 2,
        turnOrderSelection = TurnOrderSelection(seats),
        players =
            players.zip(capitals).associate { (player, capital) ->
                player.id to
                    PlayerState(
                        player = player,
                        capital = capital,
                        cash = cash,
                        misery = if (player.id == buyer) misery else MiseryStep.ZERO,
                        poolTokens = 10,
                        stockTokens = 26,
                    )
            },
        board = board,
        flow =
            TurnFlow(
                actor = buyer,
                phaseStarted = true,
                phaseBookkeepingApplied = true,
                purchaseStep = PurchaseStep.ADVANCES,
            ),
    )
}
