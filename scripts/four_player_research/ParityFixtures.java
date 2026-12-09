import dev.aragos.aor.*;
import dev.aragos.aor.ai.BotDifficulty;
import dev.aragos.aor.ai.BotModelKt;
import java.lang.reflect.Method;
import java.nio.file.Path;
import java.util.*;
import java.util.stream.IntStream;

/** Streams the actual hosted work packet and the corresponding research decision for generated games. */
public final class ParityFixtures {
    private static final long DEAL_SEED = 161205700L;
    private static final String LEASE = "f44cf1ae-b9ff-4a88-91ca-e42fd5f615c0";

    public static void main(String[] args) throws Exception {
        var research = new ReleasedHard(Path.of(args[0]));
        String version = BotModelKt.hardAutomataVersion(4);
        if (!version.equals(ReleasedHard.VERSION)) {
            throw new IllegalStateException("The server selected a different four-player controller: " + version);
        }
        // Exercise the release's own server packet builder, independent of the research adapter.
        Method hostedWork = BotAutomation.class.getDeclaredMethod("work", StoredGame.class, long.class);
        hostedWork.setAccessible(true);
        for (var map : MapRule.values()) {
            boolean modified = map == MapRule.EUROPEAN;
            var rules = new RuleOptions(modified, InitialCardRule.ANY, false, map, modified);
            long seed = DEAL_SEED + map.ordinal();
            var random = new Random(seed);
            var driver = new GameDriver(new SetupRandom() {
                public List<String> shuffle(List<String> cards) {
                    var result = new ArrayList<>(cards);
                    Collections.shuffle(result, random);
                    return result;
                }
                public List<DieRoll> roll(int count) {
                    return IntStream.range(0, count).mapToObj(i -> new DieRoll(1 + random.nextInt(6))).toList();
                }
            });
            var players = IntStream.rangeClosed(1, 4)
                .mapToObj(i -> new Player(new PlayerId("p" + i), "Actor " + i)).toList();
            var bots = new LinkedHashMap<PlayerId, AutomatedPlayer>();
            for (int i = 0; i < players.size(); i++) {
                bots.put(players.get(i).getId(), new AutomatedPlayer(BotDifficulty.HARD, version, 73193 + i));
            }
            var header = new GameHeader(players, players.getFirst().getId(),
                GameKt.RULES_VERSION, GameKt.DATA_VERSION, 1, 1, 1);
            var created = driver.create(new UUID(0, seed).toString(), header, Map.of(), rules, UndoPolicy.LINEAR_GAME);
            var game = created;
            int step = 0;
            var json = JsonKt.getJson();
            while (game.state().getStage() != Stage.FINISHED) {
                if (++step > 5000) throw new IllegalStateException("Parity fixture failed to finish");
                var work = (BotWork) hostedWork.invoke(BotAutomation.INSTANCE, forHostedProjection(game, bots), 0L);
                if (work.getObservations().isEmpty()) {
                    throw new IllegalStateException("No hosted work at " + map + " step " + step
                        + ", status " + game.getStatus() + ", stage " + game.state().getStage()
                        + ", prompts " + game.state().prompts() + ", runner " + game.getBotRunner());
                }
                var job = work.getObservations().getFirst();
                var sim = research.decide(game.state(), job.getSeat(), job.getSeed());
                var responses = Optional.ofNullable(job.getCommandResponses()).orElse(Map.of());
                if (!sim.observation().equals(job.getObservation()) || !Objects.equals(sim.initiative(), job.getInitiative())
                    || !Objects.equals(sim.finish(), job.getFinish()) || !sim.responses().equals(responses)) {
                    throw new IllegalStateException("Research / server packet disagreement at " + map + " step " + step);
                }
                var data = json.createObjectNode();
                data.put("map", map.name()).put("dealSeed", seed).put("step", step).put("command", sim.command());
                data.set("job", json.valueToTree(job));
                long paid = sim.view().getPatronageOffers().stream().filter(p -> p.getCost() > 0).count();
                data.put("paidOffers", paid);
                data.put("filteredPaidOffers", sim.view().getPatronageOffers().stream()
                    .filter(p -> p.getCost() > 0)
                    .filter(p -> sim.observation().getCandidates().stream().noneMatch(c -> c.getCommand().equals(p.getCommand())))
                    .count());
                System.out.println(data);
                game = driver.submit(game, job.getSeat(), sim.command());
            }
            System.out.println(json.createObjectNode().put("finished", map.name()).put("steps", step));
        }
    }

    // Hosting requires a human. Attach all four controllers only to the observation snapshot,
    // so the hosted game's all-humans-in-Chaos closure cannot truncate these generated fixtures.
    private static StoredGame forHostedProjection(StoredGame created, Map<PlayerId, AutomatedPlayer> bots) {
        var projected = created.copy(created.getFileVersion(), created.getId(), created.getHeader(), created.getCredentials(),
                created.getRevisions(), created.getName(), created.getPendingBids(), created.getSubmissionVersions(),
                created.getSubmissionReceipts(), created.getPlans(), created.getPlanVersions(), created.getPlanReceipts(),
                created.getPlanExecutions(), created.getMemberships(), created.getCreatedAt(), created.getInitialStatus(),
                created.getBaseRevision(), created.getPreviousArchive(), bots,
                new BotRunnerState(1, false, LEASE, Long.MAX_VALUE, List.of(), false, null, null));
        projected.rememberValidatedState$dev_aragos_aor_server(created.state());
        return projected;
    }
}
