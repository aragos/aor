package dev.aragos.aor

import com.fasterxml.jackson.annotation.JsonIgnoreProperties
import com.fasterxml.jackson.databind.node.ObjectNode
import java.security.MessageDigest
import java.sql.Connection
import java.util.UUID

/**
 * PostgreSQL storage keeps immutable revision rows and private submissions in one transaction. A
 * row lock serializes writers across server instances, including unchanged-revision sealed bids.
 */
class PostgresGameStore(internal val database: PostgresDatabase) : ManagedGameStore, AutoCloseable {
    private data class Cached(val version: Long, val game: StoredGame)

    private data class Row(
        val id: String,
        val revision: Int,
        val version: Long,
        val document: ObjectNode,
    )

    private val cache = LinkedHashMap<String, Cached>(32, .75f, true)

    override fun create(game: StoredGame) {
        val root = encoded(game)
        database.write { connection ->
            val listing = GameDirectory.summary(game, null)
            connection
                .prepareStatement(
                    """
                    INSERT INTO games (id, document, revision, listing_status, stage)
                    VALUES (?, ?::jsonb, ?, ?, ?)
                    """
                        .trimIndent()
                )
                .use { statement ->
                    statement.setObject(1, key(game.id))
                    statement.setString(2, metadata(root).toString())
                    statement.setInt(3, game.revision)
                    statement.setString(4, listing.status.name)
                    statement.setString(5, listing.stage?.name)
                    statement.executeUpdate()
                }
            insertRevisions(connection, game.id, game.revisions)
            writePlayers(connection, game)
        }
    }

    override fun read(id: String): StoredGame = database.read { connection ->
        val row = row(connection, id)
        if (connection.isReadOnly) {
            cached(row)?.let {
                return@read it
            }
        }
        val game = decode(connection, row)
        if (connection.isReadOnly) {
            remember(id, Cached(row.version, game))
        }
        game
    }

    override fun update(id: String, transform: (StoredGame) -> StoredGame): StoredGame {
        val ownsTransaction = !database.inTransaction
        val updated = database.write { connection ->
            val row = row(connection, id, lock = true)
            val current =
                if (ownsTransaction) {
                    cached(row) ?: decode(connection, row)
                } else {
                    decode(connection, row)
                }
            val next = transform(current)
            require(next.id == id) { "An update cannot change the game ID." }
            val prefixSize = current.revisions.size
            require(
                next.revisions.size >= prefixSize &&
                    next.revisions.subList(0, prefixSize) == current.revisions
            ) {
                "Updates must retain every earlier immutable revision."
            }
            require(
                next.header == current.header &&
                    next.memberships == current.memberships &&
                    next.credentials == current.credentials &&
                    next.bots == current.bots
            ) {
                "Ordinary writes cannot change game registration or compatibility versions."
            }
            GameDocuments.validateUpdate(current, next)
            val metadata = addDirectory(metadataJson.valueToTree<ObjectNode>(next), next)
            insertRevisions(connection, id, next.revisions.subList(prefixSize, next.revisions.size))
            writePlayers(connection, next)
            writeRow(connection, row, next, metadata)
            Cached(row.version + 1, next)
        }
        // Only the transaction owner knows that commit succeeded. Ambient transactions bypass
        // the cache, including reads of their own uncommitted updates and eventual rollbacks.
        if (ownsTransaction) remember(id, updated)
        return updated.game
    }

    private fun cached(row: Row): StoredGame? =
        synchronized(cache) {
            cache[row.id]?.takeIf { it.version == row.version }?.game
        }

    private fun remember(id: String, value: Cached) =
        synchronized(cache) {
            // A slower reader or writer may finish publication after a newer transaction commits.
            if ((cache[id]?.version ?: 0) <= value.version) cache[id] = value
            if (cache.size > 32) cache.remove(cache.keys.first())
        }

    override fun ids(after: String?, limit: Int, created: GameCreationDates): List<String> =
        gameIds(after, limit, playtestsOnly = false, created = created)

    override fun playtestIds(after: String?, limit: Int): List<String> =
        gameIds(after, limit, playtestsOnly = true)

    private fun gameIds(
        after: String?,
        limit: Int,
        playtestsOnly: Boolean,
        created: GameCreationDates = GameCreationDates(null, null),
    ): List<String> = database.read { connection ->
        require(limit > 0) { "A game-ID page requires a positive limit." }
        val cursor = after?.let(::key)
        connection
            .prepareStatement(
                """
                SELECT id FROM games WHERE (?::uuid IS NULL OR id > ?::uuid)
                    AND (NOT ? OR document->'playtest'->>'version' IS NOT NULL)
                    AND (?::bigint IS NULL OR (document->>'createdAt')::bigint >= ?)
                    AND (?::bigint IS NULL OR (document->>'createdAt')::bigint < ?)
                ORDER BY id LIMIT ?
                """
                    .trimIndent()
            )
            .use { statement ->
                statement.setObject(1, cursor)
                statement.setObject(2, cursor)
                statement.setBoolean(3, playtestsOnly)
                statement.setObject(4, created.startMillis)
                statement.setObject(5, created.startMillis)
                statement.setObject(6, created.endMillisExclusive)
                statement.setObject(7, created.endMillisExclusive)
                statement.setInt(8, limit)
                statement.executeQuery().use { rows ->
                    buildList {
                        while (rows.next()) {
                            add(rows.getString("id"))
                        }
                    }
                }
            }
    }

    override fun document(id: String): String = database.read { connection ->
        document(connection, row(connection, id)).toString()
    }

    override fun <T> withPlaytestAssignment(
        account: AccountId,
        block: (PlaytestVersion?) -> T,
    ): T = database.write { connection ->
        // A separate statement takes a fresh READ COMMITTED snapshot after a competing creator
        // commits, even when the account did not yet have any games to lock.
        connection.prepareStatement("SELECT id FROM accounts WHERE id = ? FOR NO KEY UPDATE").use {
            statement ->
            statement.setString(1, account.value)
            statement.executeQuery().use { rows ->
                if (!rows.next()) throw ServiceFailure(400, "UNREGISTERED_PLAYER")
            }
        }
        block(latestPlaytest(connection, account))
    }

    private fun latestPlaytest(connection: Connection, account: AccountId): PlaytestVersion? =
        connection
            .prepareStatement(
                """
                SELECT g.document->'playtest'->>'version' AS version
                FROM game_players p JOIN games g ON g.id = p.game_id
                WHERE p.account_id = ? AND g.document->'playtest'->>'version' IS NOT NULL
                ORDER BY (g.document->>'createdAt')::bigint DESC, g.id DESC
                LIMIT 1
                """
                    .trimIndent()
            )
            .use { statement ->
                statement.setString(1, account.value)
                statement.executeQuery().use { rows ->
                    if (rows.next()) PlaytestVersion.valueOf(rows.getString("version")) else null
                }
            }

    override fun armedPlanIds(after: String?, limit: Int): List<String> =
        database.read { connection ->
            require(limit > 0) { "A plan-recovery page requires a positive limit." }
            val cursor = after?.let(::key)
            connection
                .prepareStatement(
                    """
                    SELECT id FROM games
                    WHERE (?::uuid IS NULL OR id > ?::uuid)
                        AND EXISTS (
                            SELECT 1 FROM jsonb_each(
                                CASE WHEN jsonb_typeof(document->'plans') = 'object'
                                    THEN document->'plans' ELSE '{}'::jsonb END
                            ) AS plan
                            WHERE plan.value->>'armed' = 'true'
                        )
                    ORDER BY id LIMIT ?
                    """
                        .trimIndent()
                )
                .use { statement ->
                    statement.setObject(1, cursor)
                    statement.setObject(2, cursor)
                    statement.setInt(3, limit)
                    statement.executeQuery().use { rows ->
                        buildList {
                            while (rows.next()) {
                                add(rows.getString("id"))
                            }
                        }
                    }
                }
        }

    override fun checkpoint(
        id: String,
        expectedRevision: Int,
        transform: (String, String) -> StoredGame,
    ): StoredGame = database.write { connection ->
        val row = row(connection, id, lock = true)
        if (row.revision != expectedRevision) throw ServiceFailure(409, "STALE_REVISION")
        val original = document(connection, row)
        val contents = original.toString()
        val hash =
            MessageDigest.getInstance("SHA-256").digest(contents.toByteArray()).joinToString("") {
                "%02x".format(it)
            }
        val reference = "$expectedRevision-$hash.json"
        val replacement = transform(contents, reference)
        val root = encoded(replacement)
        val preservesHistory =
            replacement.revisions.last().storageArchive == reference &&
                replacement.baseRevision == original.field("baseRevision").integer() &&
                replacement.previousArchive ==
                    original["previousArchive"]?.takeUnless { it.isNull }?.string() &&
                replacement.revisions.dropLast(1) == GameDocuments.read(id, contents).revisions &&
                replacement.revisions.last().storageArchive == reference
        require(
            replacement.id == id &&
                replacement.revision == expectedRevision + 1 &&
                ((replacement.baseRevision == expectedRevision &&
                    replacement.previousArchive == reference) || preservesHistory)
        ) {
            "An archived update must advance one revision and retain its source archive."
        }
        require(
            root["header"]["players"] == original["header"]["players"] &&
                root["header"]["creatorId"] == original["header"]["creatorId"] &&
                root["memberships"] == original["memberships"] &&
                root["credentials"] == original["credentials"] &&
                root["bots"] == (original["bots"] ?: json.createObjectNode())
        ) {
            "A checkpoint cannot change game registration or membership."
        }
        retainArchive(id, reference, contents)
        if (preservesHistory) {
            insertRevisions(connection, id, listOf(replacement.revisions.last()))
        } else {
            connection.prepareStatement("DELETE FROM game_revisions WHERE game_id = ?").use {
                statement ->
                statement.setObject(1, key(id))
                statement.executeUpdate()
            }
            insertRevisions(connection, id, replacement.revisions)
        }
        writePlayers(connection, replacement)
        writeRow(connection, row, replacement, metadata(root))
        replacement
    }

    override fun purge(id: String, expectedRevision: Int) {
        database.write { connection ->
            val row = row(connection, id, lock = true)
            if (row.revision != expectedRevision) throw ServiceFailure(409, "STALE_REVISION")
            connection.prepareStatement("DELETE FROM games WHERE id = ?").use { statement ->
                statement.setObject(1, key(id))
                statement.executeUpdate()
            }
        }
        synchronized(cache) { cache.remove(id) }
    }

    override fun archives(id: String): List<String> = database.read { connection ->
        connection
            .prepareStatement("SELECT name FROM game_archives WHERE game_id = ? ORDER BY name")
            .use { statement ->
                statement.setObject(1, key(id))
                statement.executeQuery().use { rows ->
                    buildList {
                        while (rows.next()) {
                            add(rows.getString("name"))
                        }
                    }
                }
            }
    }

    override fun archivedDocument(id: String, name: String): String = database.read {
        archive(it, id, name)
    }

    /** Import retains exact archive bytes and rejects a name that does not match its contents. */
    internal fun retainArchive(id: String, name: String, contents: String) {
        GameDocuments.requireArchive(name)
        val hash =
            MessageDigest.getInstance("SHA-256").digest(contents.toByteArray()).joinToString("") {
                "%02x".format(it)
            }
        require(name.substringAfter('-').removeSuffix(".json") == hash) {
            "Archive contents must match their SHA-256 name."
        }
        database.write { connection ->
            connection
                .prepareStatement(
                    """
                    INSERT INTO game_archives (game_id, name, contents) VALUES (?, ?, ?)
                    ON CONFLICT DO NOTHING
                    """
                        .trimIndent()
                )
                .use { statement ->
                    statement.setObject(1, key(id))
                    statement.setString(2, name)
                    statement.setString(3, contents)
                    if (statement.executeUpdate() == 0) {
                        require(archive(connection, id, name) == contents) {
                            "Existing archives are immutable."
                        }
                    }
                }
        }
    }

    /**
     * Filters read only indexed directory/membership projections, without parsing game histories.
     */
    override fun listGames(
        viewer: AccountId?,
        scope: GameListScope,
        status: GameListStatus?,
        after: String?,
        limit: Int,
        accounts: AccountStore?,
    ): GamePage = database.read { connection ->
        val cursor = after?.let(::key)
        val sql =
            """
            WITH directory AS (
                SELECT g.id, g.revision, g.document, p.needs_move,
                    (SELECT jsonb_object_agg(m.seat, m.account_id)
                            FILTER (WHERE m.account_id IS NOT NULL)
                        FROM game_players m WHERE m.game_id = g.id) AS memberships,
                    (SELECT jsonb_agg(m.seat) FROM game_players m
                        WHERE m.game_id = g.id AND m.needs_move) AS action_players,
                    CASE WHEN g.document->>'fileVersion' <> '7'
                        OR NOT (g.document->'header'->>'rulesVersion' = ANY (?))
                        OR NOT (g.document->'header'->>'dataVersion' = ANY (?)) THEN 'UNAVAILABLE'
                        ELSE g.listing_status END AS base_status,
                    g.stage
                FROM games g LEFT JOIN game_players p ON p.game_id = g.id AND p.account_id = ?
                WHERE (? OR (p.account_id IS NOT NULL) = ?)
                    AND (?::uuid IS NULL OR g.id > ?::uuid)
            )
            SELECT *, CASE WHEN base_status = 'ONGOING' AND needs_move
                THEN 'MY_MOVE' ELSE base_status END AS viewer_status
            FROM directory
            WHERE (?::text IS NULL OR base_status = ?
                OR (? = 'MY_MOVE' AND base_status = 'ONGOING' AND needs_move))
                AND (NOT ? OR (memberships IS NOT NULL AND base_status <> 'UNAVAILABLE'))
            ORDER BY id LIMIT ?
            """
                .trimIndent()
        val games =
            connection.prepareStatement(sql).use { statement ->
                statement.setArray(
                    1,
                    connection.createArrayOf("text", arrayOf(RULES_VERSION, LEGACY_RULES_VERSION)),
                )
                statement.setArray(
                    2,
                    connection.createArrayOf(
                        "text",
                        CatalogVersion.entries.map(CatalogVersion::wireValue).toTypedArray(),
                    ),
                )
                statement.setString(3, viewer?.value)
                statement.setBoolean(4, scope == GameListScope.ALL || scope == GameListScope.PUBLIC)
                statement.setBoolean(5, scope == GameListScope.OWN)
                statement.setObject(6, cursor)
                statement.setObject(7, cursor)
                statement.setString(8, status?.name)
                statement.setString(9, status?.name)
                statement.setString(10, status?.name)
                statement.setBoolean(11, scope == GameListScope.PUBLIC)
                statement.setInt(12, limit + 1)
                statement.executeQuery().use { rows ->
                    buildList {
                        while (rows.next()) {
                            val root = json.readTree(rows.getString("document"))
                            val memberships =
                                rows.getString("memberships")?.let(json::readTree)
                                    ?: json.createObjectNode()
                            val viewStatus = GameListStatus.valueOf(rows.getString("viewer_status"))
                            add(
                                GameSummary(
                                    rows.getString("id"),
                                    root.field("createdAt").longInteger(),
                                    rows.getInt("revision"),
                                    viewStatus,
                                    if (viewStatus == GameListStatus.UNAVAILABLE) {
                                        null
                                    } else {
                                        Stage.valueOf(rows.getString("stage"))
                                    },
                                    root.field("header").field("players").array().map { player ->
                                        Player(
                                            PlayerId(player.field("id").string()),
                                            accounts?.playerName(
                                                memberships[player.field("id").string()]
                                                    ?.textValue(),
                                                player.field("name").string(),
                                            ) ?: player.field("name").string(),
                                        )
                                    },
                                    viewStatus == GameListStatus.MY_MOVE,
                                    GameDirectory.displayName(root),
                                    if (viewStatus == GameListStatus.UNAVAILABLE) {
                                        emptyList()
                                    } else {
                                        root["actionPlayers"]?.map { PlayerId(it.string()) }
                                            ?: rows
                                                .getString("action_players")
                                                ?.let { actionPlayers ->
                                                    json.readTree(actionPlayers).map {
                                                        PlayerId(it.asText())
                                                    }
                                                }
                                                .orEmpty()
                                    },
                                    root["consentResponders"]
                                        ?.map { PlayerId(it.string()) }
                                        .orEmpty(),
                                    root["consentResponders"]?.any { responder ->
                                        viewer != null &&
                                            memberships[responder.string()]?.asText() ==
                                                viewer.value
                                    } == true,
                                    root["actionPlayers"]?.any { actor ->
                                        viewer != null &&
                                            memberships[actor.string()]?.asText() == viewer.value
                                    } ?: (viewStatus == GameListStatus.MY_MOVE),
                                )
                            )
                        }
                    }
                }
            }
        GamePage(games.take(limit), games.takeIf { it.size > limit }?.get(limit - 1)?.id)
    }

    private fun row(connection: Connection, id: String, lock: Boolean = false): Row {
        val sql =
            "SELECT id, revision, storage_version, document FROM games WHERE id = ?" +
                if (lock) " FOR UPDATE" else ""
        return connection.prepareStatement(sql).use { statement ->
            statement.setObject(1, key(id))
            statement.executeQuery().use { rows ->
                if (!rows.next()) throw ServiceFailure(404, "GAME_NOT_FOUND")
                Row(
                    id,
                    rows.getInt("revision"),
                    rows.getLong("storage_version"),
                    json.readTree(rows.getString("document")) as ObjectNode,
                )
            }
        }
    }

    private fun decode(connection: Connection, row: Row): StoredGame =
        GameDocuments.read(row.id, document(connection, row))

    private fun document(connection: Connection, row: Row): ObjectNode {
        val root = row.document.deepCopy()
        root.remove(listOf("actionPlayers", "consentResponders"))
        root.put("id", row.id)
        root.put("revision", row.revision)
        val revisions = root.putArray("revisions")
        connection
            .prepareStatement(
                "SELECT revision, payload FROM game_revisions WHERE game_id = ? ORDER BY revision"
            )
            .use { statement ->
                statement.setObject(1, key(row.id))
                statement.executeQuery().use { rows ->
                    while (rows.next()) {
                        val revision = json.readTree(rows.getString("payload")) as ObjectNode
                        revision.put("id", rows.getInt("revision"))
                        revisions.add(revision)
                    }
                }
            }
        val memberships = root.putObject("memberships")
        val credentials = root.putObject("credentials")
        connection
            .prepareStatement(
                """
                SELECT seat, account_id, credential_hash FROM game_players
                WHERE game_id = ? ORDER BY seat
                """
                    .trimIndent()
            )
            .use { statement ->
                statement.setObject(1, key(row.id))
                statement.executeQuery().use { rows ->
                    while (rows.next()) {
                        val account = rows.getString("account_id")
                        if (account != null) memberships.put(rows.getString("seat"), account)
                        else if (rows.getString("credential_hash") != null)
                            credentials.put(
                                rows.getString("seat"),
                                rows.getString("credential_hash"),
                            )
                    }
                }
            }
        return root
    }

    private fun insertRevisions(connection: Connection, id: String, revisions: List<Revision>) {
        if (revisions.isEmpty()) return
        connection
            .prepareStatement(
                "INSERT INTO game_revisions (game_id, revision, payload) VALUES (?, ?, ?::jsonb)"
            )
            .use { statement ->
                revisions.forEach { revision ->
                    val payload = json.valueToTree<ObjectNode>(revision).apply { remove("id") }
                    statement.setObject(1, key(id))
                    statement.setInt(2, revision.id)
                    statement.setString(3, payload.toString())
                    statement.addBatch()
                }
                statement.executeBatch()
            }
    }

    private fun writePlayers(connection: Connection, game: StoredGame) {
        val summary = GameDirectory.summary(game, null)
        val actionPlayers = summary.actionPlayers + summary.consentResponders
        connection
            .prepareStatement(
                """
                INSERT INTO game_players (game_id, seat, account_id, credential_hash, needs_move, automated)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (game_id, seat) DO UPDATE SET account_id = EXCLUDED.account_id,
                    credential_hash = EXCLUDED.credential_hash, needs_move = EXCLUDED.needs_move,
                    automated = EXCLUDED.automated
                """
                    .trimIndent()
            )
            .use { statement ->
                game.header.players.forEach { player ->
                    val account = game.memberships[player.id]
                    statement.setObject(1, key(game.id))
                    statement.setString(2, player.id.value)
                    statement.setString(3, account)
                    statement.setString(4, game.credentials[player.id])
                    statement.setBoolean(
                        5,
                        player.id in actionPlayers,
                    )
                    statement.setBoolean(6, player.id in game.bots)
                    statement.addBatch()
                }
                statement.executeBatch()
            }
    }

    private fun writeRow(
        connection: Connection,
        previous: Row,
        game: StoredGame,
        metadata: ObjectNode,
    ) {
        val listing = GameDirectory.summary(game, null)
        connection
            .prepareStatement(
                """
                UPDATE games SET document = ?::jsonb, revision = ?,
                    storage_version = storage_version + 1, listing_status = ?, stage = ?
                WHERE id = ? AND storage_version = ?
                """
                    .trimIndent()
            )
            .use { statement ->
                statement.setString(1, metadata.toString())
                statement.setInt(2, game.revision)
                statement.setString(3, listing.status.name)
                statement.setString(4, listing.stage?.name)
                statement.setObject(5, key(game.id))
                statement.setLong(6, previous.version)
                if (statement.executeUpdate() != 1) throw ServiceFailure(409, "STALE_REVISION")
            }
    }

    private fun archive(connection: Connection, id: String, name: String): String {
        GameDocuments.requireArchive(name)
        return connection
            .prepareStatement("SELECT contents FROM game_archives WHERE game_id = ? AND name = ?")
            .use { statement ->
                statement.setObject(1, key(id))
                statement.setString(2, name)
                statement.executeQuery().use { rows ->
                    if (!rows.next()) throw ServiceFailure(404, "ARCHIVE_NOT_FOUND")
                    rows.getString("contents")
                }
            }
    }

    private fun encoded(game: StoredGame): ObjectNode =
        addDirectory(json.readTree(GameDocuments.write(game)) as ObjectNode, game)

    private fun addDirectory(root: ObjectNode, game: StoredGame): ObjectNode = root.apply {
        val summary = GameDirectory.summary(game, null)
        set<com.fasterxml.jackson.databind.JsonNode>(
            "actionPlayers",
            json.valueToTree(summary.actionPlayers),
        )
        set<com.fasterxml.jackson.databind.JsonNode>(
            "consentResponders",
            json.valueToTree(summary.consentResponders),
        )
    }

    private fun metadata(root: ObjectNode): ObjectNode =
        root.deepCopy().apply {
            remove(listOf("id", "revision", "revisions", "memberships", "credentials"))
        }

    private fun key(id: String): UUID {
        GameDocuments.requireId(id)
        return UUID.fromString(id)
    }

    override fun close() {
        database.close()
    }
}

/** SQL stores revisions and seat access in separate tables. */
@JsonIgnoreProperties("id", "revision", "revisions", "memberships", "credentials")
private abstract class SqlGameMetadata

private val metadataJson = json.copy().addMixIn(StoredGame::class.java, SqlGameMetadata::class.java)
