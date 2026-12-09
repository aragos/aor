package dev.aragos.aor.training

import dev.aragos.aor.FinalAdvanceGuard
import dev.aragos.aor.ai.BotDifficulty
import dev.aragos.aor.ai.BotModel
import dev.aragos.aor.ai.BotModels
import java.nio.file.Files
import java.nio.file.Path
import java.time.Duration
import java.time.Instant
import kotlin.random.Random

/** Resource-bounded, resumable offline training; it never starts a production service. */
fun main(arguments: Array<String>) {
    if (
        arguments.toList().chunked(2).any {
            it.size == 2 && it[0] == "--mode" && it[1] in RobustTokenMain.modes
        }
    ) {
        RobustTokenMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().chunked(2).any {
            it.size == 2 && it[0] == "--mode" && it[1] in CoordinatedWinScreenMain.modes
        }
    ) {
        CoordinatedWinScreenMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().chunked(2).any {
            it.size == 2 && it[0] == "--mode" && it[1] in CoordinatedWinMain.modes
        }
    ) {
        CoordinatedWinMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().chunked(2).any {
            it.size == 2 && it[0] == "--mode" && it[1] in CoordinatedWinQualificationMain.modes
        }
    ) {
        CoordinatedWinQualificationMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().chunked(2).any {
            it.size == 2 && it[0] == "--mode" && it[1] in CoordinatedQualificationMain.modes
        }
    ) {
        CoordinatedQualificationMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in CoordinatedEsScreenMain.modes
        }
    ) {
        CoordinatedEsScreenMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any { it[0] == "--mode" && it[1] in CoordinatedEsMain.modes }
    ) {
        CoordinatedEsMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in CpePairedScreenMain.modes
        }
    ) {
        CpePairedScreenMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it[0] == "--mode" && it[1] in CpePairedMain.modes }) {
        CpePairedMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in TokenPairedScreenMain.modes
        }
    ) {
        TokenPairedScreenMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any { it[0] == "--mode" && it[1] in TokenPairedMain.modes }
    ) {
        TokenPairedMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in ExpansionBaselineMain.modes
        }
    ) {
        ExpansionBaselineMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in ExpansionFinalMain.modes
        }
    ) {
        ExpansionFinalMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" &&
                it[1] in
                    setOf(
                        "expansion-on-policy-prepare",
                        "expansion-on-policy-collect",
                        "expansion-on-policy-reproduce",
                    )
        }
    ) {
        ExpansionOnPolicyMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in setOf("purchase-plan-public", "purchase-plan-tails")
        }
    ) {
        PurchasePlanMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it[0] == "--mode" && it[1] in setOf("afterstate-collect", "afterstate-replay")
        }
    ) {
        AfterstateMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "joint-replay") }) {
        JointReproduction.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "joint-state-schema") }) {
        JointStateSchema.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "expansion-imitation-fit") }) {
        ExpansionImitationMain.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it == listOf("--mode", "expansion-opportunity-collect")
        }
    ) {
        ExpansionOpportunityMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "token-order-collect") }) {
        TokenOrderCollectionMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "token-order-replay") }) {
        TokenOrderReproduction.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "territory-value-schema") }) {
        TerritoryValueSchema.run(arguments.toList())
        return
    }
    if (
        arguments.toList().windowed(2).any {
            it in
                listOf(
                    listOf("--mode", "card-advantage-collect"),
                    listOf("--mode", "card-advantage-evaluate"),
                    listOf("--mode", "card-policy-coupling"),
                )
        }
    ) {
        CardAdvantageMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "territory-value-collect") }) {
        TerritoryValueCollectionMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "territory-collect") }) {
        TerritoryCollectionMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "joint-collect") }) {
        JointCollectionMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "card-collect") }) {
        CardCollectionMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "purchase-collect") }) {
        PurchaseCollectionMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "purchase-replay") }) {
        PurchaseReproduction.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "token-value-pilot") }) {
        TokenValuePilotMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "strategy-replay") }) {
        StrategyReplayMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "strategy-search") }) {
        StrategySearchMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "arena") }) {
        StrategyArenaMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "pilot-diagnose") }) {
        PilotDiagnosticMain.run(arguments.toList())
        return
    }
    if (arguments.toList().windowed(2).any { it == listOf("--mode", "pilot") }) {
        PilotMain.run(arguments.toList())
        return
    }
    if (arguments.contentEquals(arrayOf("--help"))) {
        println(
            """
            AoR standalone offline opponent trainer (JDK 21+).
            Use train-opponents.py for enforced CPU, memory and elapsed-time limits.
            --mode coverage|train|evaluate|evaluate-finish|train-opening|train-initiative
                --output PATH --hours HOURS (maximum 72)
            --workers N  --configurations 1..${TrainingMatrix.configurations.size}  --seeds N  --seed N
            --mode evaluate-initiative --opponents PATH --model PATH [--challenger PATH]
            --player-count 3..6
            --rounds N  --batch N  --round-seeds N  --model PATH  --difficulty EASY|NORMAL|HARD
            --opponents PATH  (ordered JSON array of model paths relative to the list)
            --mode pilot --model PATH --benchmark-games N --positions N --samples N --pairs N
            --mode pilot-diagnose --source PATH --output PATH --samples N --seed N
            --mode arena --source COMPARISON_JSON --output PATH --hours HOURS --workers N
            --mode expansion-imitation-fit --source IMITATION_JSON --output NEW_PATH
            --mode strategy-search --source SEARCH_JSON --output PATH --hours HOURS --workers N
            --mode token-value-pilot --source PILOT_JSON --output PATH --hours HOURS --workers N
            --mode expansion-opportunity-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode token-order-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode token-order-replay --source COMPLETED_COLLECTION --output NEW_PATH --hours HOURS
            --mode purchase-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode purchase-replay --source COMPLETED_COLLECTION --output NEW_PATH --hours HOURS
            --mode card-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode joint-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode territory-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode territory-value-collect --source COLLECTION_JSON --output PATH --hours HOURS --workers N
            --mode territory-value-schema --configuration ID --encoder VERSION --output SCHEMA_JSON
            card-advantage-run.py --mode collect|evaluate --source JSON --output PATH --hours HOURS
              Optional evaluation-only --batch-size 1..64 shares one JVM across explicit games.
            Native advantage worker: --mode card-advantage-collect|card-advantage-evaluate --source JSON
              --output PATH --index N --hours HOURS, or --describe true for metadata only.
              Evaluation also accepts --indices N,N,... (at most 64) instead of --index.
            --mode strategy-replay --source COMPARISON_JSON --output PATH --index N --side candidate|incumbent
            Reuse a train output directory to resume its original model and completed rounds.
            Outputs: trainer.log, coverage.json, checkpoint.json, candidate.json, model.json,
            evaluation.json, state.json and append-only games.jsonl/rounds.jsonl.
            """
                .trimIndent()
        )
        return
    }
    val options = TrainingOptions.parse(arguments.toList())
    val artifacts = TrainingArtifacts(options.output)
    val startedAt = runStart(options.output)
    val maximumDeadline = startedAt.plus(Duration.ofHours(72))
    val requestedDeadline = Instant.now().plusMillis((options.hours * 3_600_000).toLong())
    val deadline = minOf(maximumDeadline, requestedDeadline)
    require(deadline.isAfter(Instant.now())) { "This run has exhausted its three-day allowance." }
    val deadlineNanos = System.nanoTime() + Duration.between(Instant.now(), deadline).toNanos()
    val ledger = CoverageLedger(options.scope)
    val initial = TrainingArtifacts.readModel(options.model)
    val configurations = options.scope.take(options.configurations)
    val opponents = options.opponents?.let(FrozenTrainingOpponents::read)
    opponents?.snapshot(artifacts)
    val challenger =
        options.challenger?.let { path ->
            val hash = PurchaseJson.hash(path)
            val model = TrainingArtifacts.readModel(path)
            artifacts.ensureFileSnapshot(path, hash, "challenger.json")
            model
        }
    artifacts.write(
        "run.json",
        mapOf(
            "startedAt" to startedAt.toString(),
            "deadline" to deadline.toString(),
            "mode" to options.mode,
            "workers" to options.workers,
            "maxHeapBytes" to Runtime.getRuntime().maxMemory(),
            "requiredConfigurations" to options.scope.size,
            "playerCount" to options.playerCount,
            "opponentModelHashes" to opponents?.hashes,
            "opponentDifficulty" to opponents?.let { BotDifficulty.HARD },
            "requestedConfigurations" to configurations.size,
            "seedsPerConfiguration" to options.seeds,
            "baseSeed" to options.seed,
        ),
    )
    val completed: (SimulatedGame) -> Unit = { game ->
        ledger.add(game)
        artifacts.append("games.jsonl", game)
    }
    Tournaments(options.workers, deadlineNanos).use { tournaments ->
        when (options.mode) {
            "coverage" -> {
                DecisionProbes(configurations, ledger)
                tournaments.sweep(
                    configurations = configurations,
                    seedsPerConfiguration = options.seeds,
                    seedOffset = options.seed,
                    model = initial,
                    difficulty = options.difficulty,
                ) { game ->
                    completed(game)
                    artifacts.write("coverage.json", ledger.report())
                    println(
                        "Completed ${game.configuration} seed=${game.seed} " +
                            "decisions=${game.steps} elapsedMs=${game.elapsedMillis}"
                    )
                }
                artifacts.model(initial)
            }
            "evaluate",
            "evaluate-finish" -> {
                val guard =
                    if (options.mode == "evaluate-finish") {
                        FinalAdvanceGuard(currentLead = 100, projectedLead = 250)
                    } else null
                val comparison =
                    tournaments.compare(
                        candidate = initial,
                        incumbent = if (guard == null) BotModels.default else initial,
                        configurations = configurations,
                        seedsPerConfiguration = options.seeds,
                        seedOffset = options.seed,
                        heldOut = true,
                        reportMatrix = { artifacts.write("evaluation-matrix.json", it) },
                        candidateFinishGuard = guard,
                        completed = completed,
                    )
                artifacts.write("evaluation.json", comparison)
                println("Evaluation: $comparison")
            }
            "train" ->
                train(
                    options,
                    configurations,
                    initial,
                    opponents,
                    tournaments,
                    artifacts,
                    ledger,
                    completed,
                )
            "train-opening" ->
                OpeningHandTraining.run(
                    tournaments,
                    configurations,
                    options.seeds,
                    options.seed,
                    initial,
                    artifacts,
                    ledger,
                )
            "train-initiative",
            "evaluate-initiative" ->
                VariantInitiativeTraining.run(
                    tournaments,
                    configurations,
                    options.seeds,
                    options.seed,
                    initial,
                    artifacts,
                    ledger,
                    opponents?.models.orEmpty(),
                    confirmWithFinishGuard = options.mode == "evaluate-initiative",
                    challenger = challenger,
                )
            else -> error("Unknown training mode ${options.mode}.")
        }
    }
    artifacts.write("coverage.json", ledger.report())
    artifacts.write("finished.json", mapOf("at" to Instant.now().toString()))
}

private fun train(
    options: TrainingOptions,
    configurations: List<TrainingConfiguration>,
    initial: BotModel,
    opponents: FrozenTrainingOpponents?,
    tournaments: Tournaments,
    artifacts: TrainingArtifacts,
    ledger: CoverageLedger,
    completed: (SimulatedGame) -> Unit,
) {
    val signature =
        trainingSignature(
            "${options.seed}:${options.configurations}:${options.seeds}:${options.batch}" +
                options.playerCount?.let { ":players-$it" }.orEmpty() +
                (if (options.roundSeeds == 1) "" else ":round-seeds-${options.roundSeeds}") +
                opponents?.hashes?.joinToString(prefix = ":hard-opponents-", separator = ",").orEmpty()
        )
    val restored = artifacts.read("state.json")
    var state =
        if (restored != null) {
            TrainingCheckpoint.restore(restored, signature, ledger)
        } else {
            TrainingCheckpoint(signature, initial, initial, listOf(initial, BotModels.default))
        }
    if (options.model != null) {
        require(initial == state.initial) {
            "A resumed run must retain its original baseline model."
        }
    }
    state.save(artifacts, ledger)
    println("Validating rare-decision curriculum across ${options.configurations} configurations.")
    val probes = DecisionProbes(configurations, ledger)
    if (!state.warmupComplete) {
        println("Covering ${options.configurations} configurations before parameter exploration.")
        tournaments.sweep(
            configurations = configurations,
            seedsPerConfiguration = options.seeds,
            seedOffset = options.seed,
            model = state.initial,
            difficulty = BotDifficulty.NORMAL,
            skip = { configuration, seed -> ledger.contains(configuration.id, seed) },
        ) { game ->
            completed(game)
            artifacts.write("coverage.json", ledger.report())
            state.save(artifacts, ledger)
            println(
                "Coverage ${game.configuration} seed=${game.seed} elapsedMs=${game.elapsedMillis}"
            )
        }
        state = state.copy(warmupComplete = true)
        state.save(artifacts, ledger)
    }
    var champion = state.champion
    var championRegret = probes.regret(champion)
    val population = state.population.toMutableList()
    artifacts.model(champion, "checkpoint.json")
    for (round in state.nextRound until options.rounds) {
        // Leave time for an independent held-out evaluation instead of spending the whole budget.
        if (System.nanoTime() + Duration.ofMinutes(10).toNanos() >= tournaments.deadlineNanos) {
            break
        }
        val candidate =
            ModelExploration.propose(
                incumbent = champion,
                features = ledger.featureNames,
                random = Random(options.seed xor (round * 65537)),
                scale = if (round % 5 == 0) 0.35 else 0.12,
            )
        val batch =
            (0 until minOf(options.batch, options.configurations)).map { index ->
                configurations[(round * options.batch + index) % configurations.size]
            }
        val comparison =
            tournaments.compare(
                candidate = candidate,
                incumbent = champion,
                configurations = batch,
                seedsPerConfiguration = options.roundSeeds,
                seedOffset = options.seed + 100_000_000 + round * 200003,
                opponentPool =
                    opponents?.let { (it.models + population).distinct() } ?: population.toList(),
                opponentDifficulty = opponents?.let { BotDifficulty.HARD },
                completed = completed,
            )
        val candidateRegret = probes.regret(candidate)
        val accepted =
            comparison.rewardDifference > 0.015 && candidateRegret <= championRegret + 0.5
        if (accepted) {
            champion = candidate
            championRegret = candidateRegret
            population.add(candidate)
            if (population.size > 8) population.removeAt(2)
            artifacts.model(champion, "checkpoint.json")
        }
        artifacts.append(
            "rounds.jsonl",
            mapOf(
                "round" to round,
                "accepted" to accepted,
                "comparison" to comparison,
                "featureWeights" to candidate.weights.size,
                "directedRegret" to candidateRegret,
            ),
        )
        artifacts.write("coverage.json", ledger.report())
        state =
            state.copy(champion = champion, population = population.toList(), nextRound = round + 1)
        state.save(artifacts, ledger)
        println("Round $round accepted=$accepted $comparison")
    }
    artifacts.model(champion, "candidate.json")
    // These seeds never participate in parameter selection. Do not tune against this result.
    val heldOut =
        tournaments.compare(
            candidate = champion,
            incumbent = state.initial,
            configurations = configurations,
            seedsPerConfiguration = maxOf(2, options.seeds),
            seedOffset = options.seed + 1_000_000_000,
            opponentPool = opponents?.models ?: population.take(2),
            heldOut = true,
            opponentDifficulty = opponents?.let { BotDifficulty.HARD },
            reportMatrix = { artifacts.write("evaluation-matrix.json", it) },
            completed = completed,
        )
    val completeCoverage =
        configurations.size == options.scope.size &&
            ledger.missingDecisionTypes.isEmpty() &&
            ledger.missingCards.isEmpty()
    val promoted = completeCoverage && heldOut.lower95 > 0.0
    artifacts.write(
        "evaluation.json",
        mapOf(
            "promoted" to promoted,
            "comparison" to heldOut,
            "criterion" to
                "All ${options.scope.size} selected-scope setups, cards and decisions " +
                    "with a positive paired 95% lower reward bound",
            "missingDecisionTypes" to ledger.missingDecisionTypes.sorted(),
            "missingCards" to ledger.missingCards.sorted(),
        ),
    )
    artifacts.model(if (promoted) champion else state.initial)
    println("Held-out evaluation promoted=$promoted $heldOut")
}

/** A resumed output directory retains its original three-day deadline. */
private fun runStart(output: Path): Instant {
    val path = output.resolve("started-at.txt")
    if (Files.exists(path)) return Instant.parse(Files.readString(path).trim())
    val now = Instant.now()
    Files.writeString(path, now.toString(), java.nio.file.StandardOpenOption.CREATE_NEW)
    return now
}

private data class TrainingOptions(
    val mode: String,
    val output: Path,
    val model: Path?,
    val workers: Int,
    val hours: Double,
    val configurations: Int,
    val playerCount: Int?,
    val scope: List<TrainingConfiguration>,
    val opponents: Path?,
    val challenger: Path?,
    val seeds: Int,
    val seed: Int,
    val rounds: Int,
    val roundSeeds: Int,
    val batch: Int,
    val difficulty: BotDifficulty,
) {
    companion object {
        fun parse(arguments: List<String>): TrainingOptions {
            require(arguments.size % 2 == 0) { "Use --option value pairs for training arguments." }
            val fields = arguments.chunked(2).associate { it[0] to it[1] }
            require(fields.size == arguments.size / 2) { "Training options may not repeat." }
            val allowed =
                setOf(
                    "--mode",
                    "--output",
                    "--model",
                    "--workers",
                    "--hours",
                    "--configurations",
                    "--player-count",
                    "--opponents",
                    "--challenger",
                    "--seeds",
                    "--seed",
                    "--rounds",
                    "--round-seeds",
                    "--batch",
                    "--difficulty",
                )
            require(fields.keys.all(allowed::contains)) { "Unknown training option." }
            val cpus =
                System.getenv("AOR_TRAINING_MACHINE_CPUS")?.toIntOrNull()
                    ?: Runtime.getRuntime().availableProcessors()
            val playerCount = fields["--player-count"]?.toInt()
            require(playerCount == null || playerCount in 3..6) {
                "The training player count must be between three and six."
            }
            val scope =
                TrainingMatrix.stratified.filter {
                    playerCount == null || it.playerCount == playerCount
                }
            val options =
                TrainingOptions(
                    mode = fields["--mode"] ?: "coverage",
                    output = Path.of(fields["--output"] ?: ".aor-training/run"),
                    model = fields["--model"]?.let(Path::of),
                    workers =
                        fields["--workers"]?.toInt() ?: ((cpus * 0.8).toInt() - 2).coerceAtLeast(1),
                    hours = fields["--hours"]?.toDouble() ?: 12.0,
                    configurations = fields["--configurations"]?.toInt() ?: scope.size,
                    playerCount = playerCount,
                    scope = scope,
                    opponents = fields["--opponents"]?.let(Path::of),
                    challenger = fields["--challenger"]?.let(Path::of),
                    seeds = fields["--seeds"]?.toInt() ?: 1,
                    seed = fields["--seed"]?.toInt() ?: 19790531,
                    rounds = fields["--rounds"]?.toInt() ?: 96,
                    roundSeeds = fields["--round-seeds"]?.toInt() ?: 1,
                    batch = fields["--batch"]?.toInt() ?: 16,
                    difficulty = BotDifficulty.valueOf(fields["--difficulty"] ?: "NORMAL"),
                )
            require(
                options.mode in
                    setOf(
                        "coverage",
                        "train",
                        "evaluate",
                        "evaluate-finish",
                        "train-opening",
                        "train-initiative",
                        "evaluate-initiative",
                    )
            ) {
                "Unknown training mode ${options.mode}. See --help for the available modes."
            }
            require(options.hours.isFinite() && options.hours > 0.0 && options.hours <= 72.0) {
                "A training invocation may run for more than zero and at most 72 hours."
            }
            val maxConfigurations = scope.size
            require(options.configurations in 1..maxConfigurations) {
                "Use between 1 and $maxConfigurations configurations."
            }
            require(options.seeds in 1..1000) { "Use between 1 and 1000 seeds per configuration." }
            require(options.roundSeeds in 1..8) {
                "Use between one and eight seeds per exploration round."
            }
            require(options.mode == "train" || "--round-seeds" !in fields) {
                "Round seeds are available only in train mode."
            }
            require(
                options.mode in setOf("train", "train-initiative", "evaluate-initiative") ||
                    options.opponents == null
            ) {
                "An opponent roster requires train, train-initiative, or evaluate-initiative mode."
            }
            require(options.mode != "evaluate-initiative" || options.opponents != null) {
                "Initiative confirmation with the endgame guard requires a frozen opponent roster."
            }
            require(options.mode == "evaluate-initiative" || options.challenger == null) {
                "A challenger model is available only in evaluate-initiative mode."
            }
            require(options.rounds in 0..100000) { "Use between 0 and 100000 exploration rounds." }
            require(options.batch in 1..maxConfigurations) {
                "Use between 1 and $maxConfigurations configurations per round."
            }
            require(options.seed in 0..100_000_000) { "The initial seed must be 0–100000000." }
            return options
        }
    }
}
