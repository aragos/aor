package dev.aragos.aor

import java.nio.file.Path
import org.slf4j.LoggerFactory

/** Composes the local file store with the game driver at the application's boundary. */
fun createGameService(
    directory: Path = Path.of(System.getenv("AOR_DATA_DIR") ?: ".aor-data").toAbsolutePath(),
    random: SetupRandom = AuthorityRandom(),
    writer: GameWriter = AtomicGameWriter,
): GameService = GameService(store = FileGameStore(directory, writer), driver = GameDriver(random))

/** Runtime storage selection is separate from explicit, isolated file-backed test fixtures. */
fun createConfiguredGameService(environment: Map<String, String> = System.getenv()): GameService {
    val backend =
        environment["AOR_STORAGE"]
            ?: if (environment["AOR_DATABASE_URL"] != null || environment["DATABASE_URL"] != null)
                "postgres"
            else "file"
    val store =
        when (backend) {
            "postgres" ->
                PostgresGameStore(PostgresDatabase(PostgresSettings.fromEnvironment(environment)))
            "file" ->
                FileGameStore(Path.of(environment["AOR_DATA_DIR"] ?: ".aor-data").toAbsolutePath())
            else -> error("AOR_STORAGE must be postgres or file.")
        }
    DrawRenaissanceMigration.run(store).forEach { id ->
        LoggerFactory.getLogger("DrawRenaissanceMigration")
            .info("Upgraded Draw Card Renaissance timing for game {}", id)
    }
    LinearGameMigration.run(store).forEach { id ->
        LoggerFactory.getLogger("LinearGameMigration").info("Upgraded Linear game {}", id)
    }
    fun botAsset(setting: String): Path? =
        environment[setting]?.let { configured ->
            require((environment["AOR_AUTH_MODE"] ?: "local") == "local") {
                "$setting requires local authentication."
            }
            val path = Path.of(configured)
            require(path.isAbsolute) {
                "$setting requires an absolute immutable asset path."
            }
            path
        }
    val exactMarketPolicy =
        botAsset("AOR_EXACT_FOUR_MARKET_CONTROL_ASSET")?.let(ExactFourMarketPreviewPolicy::read)
    val coordinatedPolicy =
        botAsset("AOR_COORDINATED_BOT_ASSET")?.let(CoordinatedPreviewPolicy::read)
    return GameService(
        store,
        serverBotPolicy = exactMarketPolicy ?: coordinatedPolicy,
        broadBotPolicy = botAsset("AOR_BROAD_BOT_ASSET")?.let(BroadPreviewPolicy::read),
        threePlayerBotPolicy =
            botAsset("AOR_THREE_PLAYER_BOT_ASSET")?.let(BroadPreviewPolicy::readThreePlayer),
        variantBotPolicies =
            listOfNotNull(coordinatedPolicy.takeIf { exactMarketPolicy != null }) +
                PreviewResponse.entries.flatMap { response ->
                    response.playerCounts.mapNotNull { count ->
                        botAsset(response.assetSetting(count))?.let {
                            BroadPreviewPolicy.readPlaytestResponse(it, count, response)
                        }
                    }
                } +
                listOfNotNull(
                    botAsset("AOR_THREE_PLAYER_CONTINUATION_BOT_ASSET")
                        ?.let(BroadPreviewPolicy::readThreePlayerContinuation),
                    botAsset("AOR_CONTINUATION_BOT_ASSET")
                        ?.let(BroadPreviewPolicy::readContinuation),
                    botAsset("AOR_SIX_PLAYER_BOT_ASSET")?.let(BroadPreviewPolicy::readSixPlayer),
                ),
    )
}

/** Local private-link mode is only for loopback development and deterministic engine checks. */
fun createHostedServices(
    service: GameService,
    environment: Map<String, String> = System.getenv(),
): HostedServices? {
    val mode = environment["AOR_AUTH_MODE"] ?: "local"
    require(mode in setOf("local", "firebase")) { "AOR_AUTH_MODE must be local or firebase." }
    if (mode == "local") return null
    require(environment["FIREBASE_AUTH_EMULATOR_HOST"] == null) {
        "Hosted mode cannot accept authentication-emulator tokens."
    }
    val project =
        checkNotNull(environment["AOR_FIREBASE_PROJECT_ID"]) {
            "Firebase mode requires AOR_FIREBASE_PROJECT_ID."
        }
    require(project.matches(Regex("[a-z][a-z0-9-]{4,28}[a-z0-9]"))) {
        "Firebase project IDs must be 6–30 lowercase letters, digits or hyphens."
    }
    val apiKey =
        checkNotNull(environment["AOR_FIREBASE_WEB_API_KEY"]) {
            "Firebase mode requires AOR_FIREBASE_WEB_API_KEY."
        }
    require(apiKey.isNotBlank()) { "The Firebase web API key cannot be blank." }
    val store =
        service.store as? ManagedGameStore
            ?: error("Hosted mode requires operational game storage.")
    val accounts: AccountStore
    val audit: AdministrationAudit
    val transactions: StorageTransactions
    when (store) {
        is FileGameStore -> {
            accounts = FileAccountStore(store.directory.resolve("accounts.json"))
            audit = FileAdministrationAudit(store.directory.resolve("admin-audit"))
            transactions = FileTransactions
        }
        is PostgresGameStore -> {
            accounts = PostgresAccountStore(store.database)
            audit = PostgresAdministrationAudit(store.database)
            transactions = store.database
        }
        else -> error("The selected game store requires account and audit repositories.")
    }
    val administrators =
        environment["AOR_ADMIN_UIDS"]
            .orEmpty()
            .split(',')
            .map(String::trim)
            .filter(String::isNotEmpty)
            .map(::AccountId)
            .toSet()
    val creationPolicy =
        when (environment["AOR_GAME_CREATION_POLICY"] ?: "approved") {
            "approved" -> GameCreationPolicy.APPROVED
            "registered" -> GameCreationPolicy.REGISTERED
            else -> error("AOR_GAME_CREATION_POLICY must be approved or registered.")
        }
    return HostedServices(
        service,
        accounts,
        FirebaseIdentityVerifier(project),
        administrators,
        creationPolicy,
        PublicApplicationConfig(
            "firebase",
            mapOf(
                "projectId" to project,
                "apiKey" to apiKey,
                "authDomain" to "$project.firebaseapp.com",
            ),
            5000,
        ),
        GameAdministration(store, audit, transactions = transactions),
        transactions,
    )
}
