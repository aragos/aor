package dev.aragos.aor

import java.util.UUID

/**
 * One opt-in record, with game-local seat IDs only. The ID permits separate authorized log review.
 * No private actions, membership identifiers, credentials or worker seeds are included.
 */
data class PlaytestReport(
    val id: String,
    val rematchOf: UUID?,
    val revision: Int,
    val historyEdited: Boolean,
    val version: PlaytestVersion,
    val policyVersion: String,
    val human: PlayerId,
    val playerCount: Int,
    val rules: RuleOptions,
    val status: GameStatus,
    val stage: Stage,
    val createdAt: Long,
    val endedAt: Long?,
    val timedDecisions: Int,
    val totalThinkMillis: Long,
    val finalScores: List<ScoreView>,
    val response: PlaytestResponse?,
)

data class PlaytestPage(val games: List<PlaytestReport>, val nextCursor: String?)

internal fun StoredGame.playtestReport(): PlaytestReport? {
    val study = playtest ?: return null
    val state = state()
    val finished = state.stage == Stage.FINISHED
    return PlaytestReport(
        id = id,
        rematchOf = study.rematchOf,
        revision = revision,
        historyEdited = baseRevision != 0 || revisions.any { it.replaceFrom != null },
        version = study.version,
        policyVersion = bots.values.first().policyVersion,
        human = header.creatorId,
        playerCount = header.players.size,
        rules = state.rules,
        status = status,
        stage = state.stage,
        createdAt = createdAt,
        endedAt =
            when {
                status != GameStatus.ACTIVE -> revisions.last().at.takeIf { it > 0 }
                finished -> study.finishedAt
                else -> null
            },
        timedDecisions = study.decisions,
        totalThinkMillis = study.thinkMillis,
        finalScores = if (finished) ScoreView.from(state) else emptyList(),
        response = study.response,
    )
}
