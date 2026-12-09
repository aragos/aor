package dev.aragos.aor.training

import dev.aragos.aor.CardCommand
import dev.aragos.aor.CardEffectData
import dev.aragos.aor.CardEffectSpec
import dev.aragos.aor.EconomyTables
import dev.aragos.aor.Entry
import dev.aragos.aor.GameState
import dev.aragos.aor.GameTransition

/** Actual dollars contributed by markers and commodity payouts to a zero-based subject seat. */
internal class MarketEconomyTrace(private val seat: Int, playerCount: Int) {
    private val zeroMarketIncome = EconomyTables.incomeFor(playerCount).first()
    private var markerIncome = 0
    private var commodityPayout = 0
    private var incomeRounds = 0

    data class Summary(val markerIncome: Int, val commodityPayout: Int, val incomeRounds: Int)

    fun observe(before: GameState, entry: Entry, result: GameTransition) {
        val subject = before.playerIds[seat]
        for (receipt in result.receipts) {
            val income = receipt.income.firstOrNull { it.player == subject } ?: continue
            markerIncome += income.quote.baseIncome - zeroMarketIncome
            incomeRounds++
        }
        val action = entry as? Entry.Action ?: return
        val command = action.command as? CardCommand.PlayCard ?: return
        val card =
            before.playerState(action.actor).hand.single { it.reference == command.reference }
        if (CardEffectData.forCard(card.definition.id) is CardEffectSpec.CommodityChoices) {
            commodityPayout +=
                result.applied.playerState(subject).cash - before.playerState(subject).cash
        }
    }

    fun summary(): Summary = Summary(markerIncome, commodityPayout, incomeRounds)
}
