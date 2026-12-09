package dev.aragos.aor

sealed interface SystemNeed {
    data class Draw(val player: PlayerId, val reference: String, val card: String) : SystemNeed

    /** [players] attributes one die per participant, in the requested order, when nonempty. */
    data class GameRoll(
        val kind: GameRollKind,
        val diceCount: Int,
        val players: List<PlayerId> = emptyList(),
    ) : SystemNeed

    data class Trade(val owner: PlayerId, val recipient: PlayerId) : SystemNeed

    data class Shuffle(val cards: List<String>, val purpose: ShufflePurpose) : SystemNeed
}

sealed interface Prompt {
    sealed interface PlayerDecision : Prompt {
        val players: List<PlayerId>
        val choice: String
    }

    data class SinglePlayer(val player: PlayerId, override val choice: String) : PlayerDecision {
        override val players: List<PlayerId>
            get() = listOf(player)
    }

    data class MultiPlayer(
        override val players: List<PlayerId>,
        override val choice: String,
        /** Whether actions take effect together after the whole batch has submitted. */
        val batchesActions: Boolean = true,
    ) : PlayerDecision

    data class System(val need: SystemNeed) : Prompt
}
