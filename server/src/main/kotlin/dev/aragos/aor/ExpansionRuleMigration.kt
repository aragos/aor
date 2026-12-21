package dev.aragos.aor

/** Preserve all Expansion decisions, including play later superseded by a rewind. */
internal enum class ExpansionRuleMigration(
    private val field: String,
    private val rule: String,
) {
    CARAVAN("darkCaravanFromTurn", "caravan-transit"),
    EVENT_REBUILD_BONUS("eventRebuildBonusFromTurn", "event-rebuild-bonus");

    private fun needsUpgrade(source: StoredGame): Boolean =
        when (this) {
            CARAVAN -> source.header.darkCaravanFromTurn == null
            EVENT_REBUILD_BONUS ->
                source.header.eventRebuildBonusFromTurn == null &&
                    source.status == GameStatus.ACTIVE &&
                    source.state().stage != Stage.FINISHED
        }

    fun run(store: ManagedGameStore): List<String> =
        store.ids().mapNotNull { id ->
            repeat(10) {
                val root = json.readTree(store.document(id))
                val header = root["header"]
                val rulesVersion = header?.get("rulesVersion")?.asText()
                val dataVersion = header?.get("dataVersion")?.asText()
                if (
                    root["fileVersion"]?.asInt() != 7 ||
                        rulesVersion !in setOf(RULES_VERSION, LEGACY_RULES_VERSION) ||
                        CatalogVersion.entries.none { it.wireValue == dataVersion } ||
                        header?.hasNonNull(field) == true
                ) {
                    return@mapNotNull null
                }
                val source = store.read(id)
                if (!needsUpgrade(source)) return@mapNotNull null
                try {
                    store.checkpoint(id, source.revision) { contents, archive ->
                        candidate(GameDocuments.read(id, contents), archive)
                    }
                    return@mapNotNull id
                } catch (failure: ServiceFailure) {
                    if (failure.code != "STALE_REVISION") throw failure
                }
            }
            throw ServiceFailure(409, "RULES_UPGRADE_CONFLICT")
        }

    private fun candidate(source: StoredGame, archive: String): StoredGame {
        val firstTurn =
            source.latestRecordedTurn { before, _ ->
                before.turnNumber.takeIf { before.stage == Stage.EXPANSION }
            } + 1
        val header =
            when (this) {
                CARAVAN -> source.header.copy(darkCaravanFromTurn = firstTurn)
                EVENT_REBUILD_BONUS -> source.header.copy(eventRebuildBonusFromTurn = firstTurn)
            }
        val checkpoint =
            source.copy(
                header = header,
                revisions =
                    source.revisions +
                        Revision(
                            id = source.revision + 1,
                            parent = source.revision,
                            author = header.creatorId,
                            command = "upgrade-$rule",
                            entries = emptyList(),
                            adminAuthor = "system-$rule",
                            at = System.currentTimeMillis(),
                            storageArchive = archive,
                        ),
            )
        val upgraded = GameAbandonment.reconcile(source, checkpoint)
        GameDocuments.validate(upgraded)
        check(upgraded.state() == source.state().copy(header = header)) {
            "The $rule upgrade must preserve recorded gameplay."
        }
        return upgraded
    }
}
