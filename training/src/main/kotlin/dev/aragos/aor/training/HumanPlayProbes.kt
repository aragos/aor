package dev.aragos.aor.training

import com.fasterxml.jackson.databind.ObjectMapper
import dev.aragos.aor.AdvanceAcquisition
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.BoardState
import dev.aragos.aor.CardData
import dev.aragos.aor.CardLeaderInPlay
import dev.aragos.aor.CardLeaderRole
import dev.aragos.aor.CardTurnEffects
import dev.aragos.aor.Entry
import dev.aragos.aor.Epoch
import dev.aragos.aor.FinalAdvancePlan
import dev.aragos.aor.GameHeader
import dev.aragos.aor.GameState
import dev.aragos.aor.HandCard
import dev.aragos.aor.LeaderId
import dev.aragos.aor.Player
import dev.aragos.aor.PlayerAdvances
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PlayerState
import dev.aragos.aor.ProvinceId
import dev.aragos.aor.PurchaseStep
import dev.aragos.aor.Stage
import dev.aragos.aor.TextCodec
import dev.aragos.aor.TurnFlow
import dev.aragos.aor.TurnOrderSelection
import dev.aragos.aor.ai.BotModels
import dev.aragos.aor.ai.BotObservations
import dev.aragos.aor.ai.CheckpointPolicy
import dev.aragos.aor.ai.MarketProfile
import java.nio.file.Path
import java.security.MessageDigest
import java.util.HexFormat
import kotlin.io.path.readBytes

/** Directed four-player positions, evaluated through the production market checkpoint selector. */
internal object HumanPlayProbes {
    private val seats = (1..4).map { PlayerId("p$it") }
    private val actor = seats.first()
    private val rival = seats[1]
    private val capitals = listOf("venice", "genoa", "barcelona", "paris")
    private val json = ObjectMapper()

    fun run(assets: List<String>) {
        require(assets.isNotEmpty()) { "Supply at least one four-player market checkpoint asset." }
        val results =
            assets.map(Path::of).map { asset ->
                val raw = json.readTree(asset.toFile())
                val profile =
                    raw["marketProfile"]?.let {
                        MarketProfile(
                            markerScale = it.required("markerScale").doubleValue(),
                            commodityScale = it.required("commodityScale").doubleValue(),
                            earlyShift = it.required("earlyShift").doubleValue(),
                            expansion =
                                it.required("expansion").map { coefficient ->
                                    coefficient.doubleValue()
                                },
                        )
                    } ?: MarketProfile()
                val model =
                    BotModels.fromSerializedWeights(TrainingArtifacts.readModel(asset).weights)
                val policy = CheckpointPolicy(model, seats.size, true, profile)
                mapOf(
                    "checkpoint" to asset.fileName.toString(),
                    "sha256" to
                        HexFormat.of()
                            .formatHex(
                                MessageDigest.getInstance("SHA-256").digest(asset.readBytes())
                            ),
                    "patronage" to listOf(15, 25, 75, 150).map { patronage(policy, it) },
                    "capital" to capital(policy),
                    "blackDeath" to listOf(false, true).map { swap -> plague(policy, swap) },
                )
            }
        println(json.writerWithDefaultPrettyPrinter().writeValueAsString(results))
    }

    /** One market per capital; p2 leads on public score through cash. */
    private fun position(stage: Stage): GameState {
        val players =
            seats.zip(capitals).associate { (id, capital) ->
                val cash = if (id == rival) 150 else 75
                id to
                    PlayerState(
                        player = Player(id, id.value),
                        capital = capital,
                        cash = cash,
                        writtenCash = cash,
                        poolTokens = 18,
                        stockTokens = 18,
                    )
            }
        val board =
            seats.zip(capitals).fold(BoardState()) { board, (id, capital) ->
                board.placeMarker(ProvinceId(capital), id).board
            }
        return GameState(
            header = GameHeader(seats.map { Player(it, it.value) }, actor),
            stage = stage,
            currentEpoch = Epoch.TWO,
            turnNumber = 3,
            players = players,
            turnOrderSelection = TurnOrderSelection(seats),
            flow = TurnFlow(actor = actor, phaseStarted = true, phaseBookkeepingApplied = true),
            board = board,
        )
    }

    private fun GameState.choose(policy: CheckpointPolicy): String {
        val observation = BotObservations.from(this, actor)
        val finish =
            if (observation.decision == "purchase-advances") {
                FinalAdvancePlan.quote(this, viewForDecision(actor), actor)
            } else null
        return policy.choose(observation, null, finish, seed = 17)
    }

    private fun GameState.act(command: String): GameState =
        step(Entry.Action(actor, TextCodec.parseCommand(command)))

    /**
     * Follow the complete purchase sequence; record the credit actually used, not its face value.
     */
    private fun patronage(policy: CheckpointPolicy, cash: Int): Map<String, Any> {
        val start = position(Stage.PURCHASE)
        val patron =
            start
                .playerState(actor)
                .copy(
                    cash = cash,
                    writtenCash = cash,
                    advances = PlayerAdvances(listOf(AdvanceAcquisition(AdvanceId.PATRONAGE, 1))),
                )
        var state =
            start.copy(
                players = start.players + (actor to patron),
                flow = start.flow.copy(purchaseStep = PurchaseStep.ADVANCES),
                effects =
                    CardTurnEffects(
                        leaders =
                            listOf(
                                CardLeaderInPlay(
                                    LeaderId.CHARLEMAGNE,
                                    rival,
                                    CardLeaderRole.DISPLAY,
                                ),
                                CardLeaderInPlay(
                                    LeaderId.MARCO_POLO,
                                    rival,
                                    CardLeaderRole.EXPOSED,
                                    protectionCash = 5,
                                ),
                            )
                    ),
            )
        val claim = state.viewForDecision(actor).patronageOffers.single()
        val claimed = state.act(claim.command)
        val offered = BotObservations.from(claimed, actor).candidates.map { it.command }.toSet()
        val affordable =
            claimed.viewForDecision(actor).advanceOffers.filter { offer ->
                offer.price != null &&
                    "buy-advance ${offer.advance.letter}" in offered &&
                    offer.leaderDiscounts.any { it.leaderCardId == "marco-polo" }
            }
        var paid = 0
        var applied = 0L
        val commands = buildList {
            while (
                state.flow.actor == actor &&
                    state.stage == Stage.PURCHASE &&
                    state.flow.purchaseStep == PurchaseStep.ADVANCES
            ) {
                val command = state.choose(policy)
                val view = state.viewForDecision(actor)
                paid += view.patronageOffers.singleOrNull { it.command == command }?.cost ?: 0
                val offer =
                    view.advanceOffers.singleOrNull {
                        "buy-advance ${it.advance.letter}" == command
                    }
                applied +=
                    offer
                        ?.leaderDiscounts
                        ?.filter { it.leaderCardId == "marco-polo" }
                        ?.sumOf { it.amount } ?: 0
                add(command)
                check(size <= 40) { "An advance purchase trace must end." }
                state = state.act(command)
            }
        }
        return mapOf(
            "cash" to cash,
            "commands" to commands,
            "affordableIfClaimedImmediately" to
                affordable.associate { it.advance.name to it.price },
            "paid" to paid,
            "appliedCredit" to applied,
        )
    }

    /**
     * Counterfactual recapture quote conditional on successful capture and a surviving Milan base.
     */
    private fun capital(policy: CheckpointPolicy): Map<String, Any> {
        val start = position(Stage.EXPANSION)
        val genoa = ProvinceId("genoa")
        val florence = ProvinceId("florence")
        val board = start.board.placeMarker(ProvinceId("milan"), rival).board
        val state = start.copy(board = board)
        val capture = state.viewForDecision(actor).expansionOffers
        val selected = state.choose(policy)
        state.act(selected)
        val recaptureState =
            state.copy(
                board = board.remove(genoa).board.placeMarker(genoa, actor).board,
                flow = start.flow.copy(actor = rival),
            )
        val recapture =
            recaptureState.viewForDecision(rival).expansionOffers.single { it.destination == genoa }
        val capitalOffer = capture.single { it.destination == genoa }
        val other = capture.single { it.destination == florence }
        check(listOf(capitalOffer, other, recapture).all { it.blockers.isEmpty() }) {
            "Capital capture, recapture and the alternative cloth market must be legal."
        }
        return mapOf(
            "selected" to selected,
            "genoaAttackTokens" to capitalOffer.requiredTokens,
            "genoaRecaptureTokens" to recapture.requiredTokens,
            "florenceClothTokens" to other.requiredTokens,
        )
    }

    /**
     * Change board losses while retaining every area, the option to pass, and the same card seed.
     */
    private fun plague(policy: CheckpointPolicy, swapAreas: Boolean): Map<String, Any?> {
        val start = position(Stage.PLAY_CARDS)
        val markets =
            start.catalog.provinces
                .filter { it.area != null && !it.isSatellite }
                .groupBy { it.area }
        val sortedAreas = markets.keys.filterNotNull().sortedBy { it.ordinal }
        val areas = if (swapAreas) sortedAreas.asReversed() else sortedAreas
        val board =
            listOf(areas.first() to actor, areas.last() to rival).fold(BoardState()) {
                board,
                (area, seat) ->
                markets[area].orEmpty().take(2).fold(board) { result, market ->
                    result.placeMarker(market.id, seat).board
                }
            }
        val hand = listOf(HandCard("probe-plague", CardData.definition("black-death")))
        val state =
            start.copy(
                board = board,
                players = start.players + (actor to start.playerState(actor).copy(hand = hand)),
            )
        val view = state.viewForPlayer(actor)
        val choice = state.choose(policy)
        state.act(choice)
        val leader = view.scores.maxBy { it.total ?: Int.MIN_VALUE }.player
        val targets =
            view.cardOffers.single().choices.associate { target ->
                target.command to
                    target.boardLosses
                        .filter { it.markerControlLost }
                        .groupingBy { it.owner.value }
                        .eachCount()
            }
        return mapOf(
            "selected" to choice,
            "actor" to actor.value,
            "actorArea" to areas.first().name,
            "publicLeader" to leader.value,
            "markerLosses" to targets,
        )
    }
}
