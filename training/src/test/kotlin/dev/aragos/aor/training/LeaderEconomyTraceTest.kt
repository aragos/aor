package dev.aragos.aor.training

import com.google.common.truth.Truth.assertThat
import dev.aragos.aor.AdvanceAcquisition
import dev.aragos.aor.AdvanceId
import dev.aragos.aor.CardLeaderInPlay
import dev.aragos.aor.CardLeaderRole
import dev.aragos.aor.CardTurnEffects
import dev.aragos.aor.GameState
import dev.aragos.aor.LeaderId
import dev.aragos.aor.PlayerAdvances
import dev.aragos.aor.PlayerId
import dev.aragos.aor.PurchaseStep
import dev.aragos.aor.Stage
import kotlin.test.Test

class LeaderEconomyTraceTest {
    private val actor = PlayerId("p1")
    private val rival = PlayerId("p2")
    private val claimedRashid =
        CardLeaderInPlay(
            LeaderId.RASHID_AD_DIN,
            rival,
            CardLeaderRole.EXPOSED,
            protectionCash = 7,
            patronageClaimants = setOf(actor),
        )

    @Test
    fun capsRealizedPatronageSavingsAtThePriceLeftAfterOwnedLeaders() {
        val state =
            purchaseWith(
                claimedRashid,
                CardLeaderInPlay(
                    LeaderId.ST_BENEDICT,
                    PlayerId("p3"),
                    CardLeaderRole.EXPOSED,
                    patronageClaimants = setOf(actor),
                ),
            )
        val trace = LeaderEconomyTrace()

        trace.observe(state, actor, "buy-advance N")

        assertThat(trace.summary()).isEqualTo(LeaderEconomyTrace.Summary(20, 10, 0))
    }

    @Test
    fun recordsTheProtectionMoneyChargedForAnExposedLeader() {
        val state = purchaseWith(claimedRashid.copy(patronageClaimants = emptySet()))
        val trace = LeaderEconomyTrace()

        trace.observe(state, actor, "patronize rashid-ad-din")

        assertThat(trace.summary().protectionPaid).isEqualTo(7)
    }

    private fun purchaseWith(vararg exposed: CardLeaderInPlay): GameState {
        val game = jointStateFixture()
        val player =
            game
                .playerState(actor)
                .copy(advances = PlayerAdvances(listOf(AdvanceAcquisition(AdvanceId.PATRONAGE, 1))))
        return game.copy(
            stage = Stage.PURCHASE,
            flow = game.flow.copy(purchaseStep = PurchaseStep.ADVANCES),
            players = game.players + (actor to player),
            effects =
                CardTurnEffects(
                    leaders =
                        listOf(
                            CardLeaderInPlay(
                                LeaderId.DIONYSUS_EXIGUUS,
                                actor,
                                CardLeaderRole.DISPLAY,
                            ),
                            *exposed,
                        )
                ),
        )
    }
}
