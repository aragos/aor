import dev.aragos.aor.*;
import java.nio.file.Path;
import java.util.*;
import java.util.stream.IntStream;

/** Construct a reachable Purchase prompt, then give its actor a synthetic near-finish portfolio. */
public final class FinishQuote {
    public static void main(String[] args) throws Exception {
        var policy = new ReleasedHard(Path.of(args[0]));
        var random = new Random(161205703L);
        var driver = new GameDriver(new SetupRandom() {
            public List<String> shuffle(List<String> cards) {
                var shuffled = new ArrayList<>(cards);
                Collections.shuffle(shuffled, random);
                return shuffled;
            }
            public List<DieRoll> roll(int count) {
                return IntStream.range(0, count).mapToObj(i -> new DieRoll(1 + random.nextInt(6))).toList();
            }
        });
        var players = IntStream.rangeClosed(1, 4).mapToObj(i -> new Player(new PlayerId("p" + i), "Seat " + i)).toList();
        var header = new GameHeader(players, players.getFirst().getId(), GameKt.RULES_VERSION,
                GameKt.DATA_VERSION, 1, 1, 1);
        var game = driver.create(new UUID(0, 161205703L).toString(), header, Map.of(),
                new RuleOptions(), UndoPolicy.LINEAR_GAME);
        for (int i = 1; i <= 200; i++) {
            var state = game.state();
            var pending = game.getPendingBids();
            var prompt = state.prompts().getFirst();
            var actor = switch (prompt) {
                case Prompt.SinglePlayer single -> single.getPlayer();
                case Prompt.MultiPlayer multi -> multi.getPlayers().stream()
                        .filter(p -> !pending.containsKey(p)).findFirst().orElseThrow();
                default -> throw new IllegalStateException("Expected a player prompt");
            };
            if (prompt instanceof Prompt.SinglePlayer p && p.getChoice().equals("purchase-advances")) {
                var owned = Arrays.stream(AdvanceId.values()).filter(a -> a != AdvanceId.MIDDLE_CLASS)
                        .map(a -> new AdvanceAcquisition(a, 1)).toList();
                var close = state.updatePlayer$aor_core(actor, s -> s.copy(s.getPlayer(), s.getHand(),
                        s.getCapitalBid(), s.getTokenPurchase(), s.getCapital(), 1000, s.getStockTokens(),
                        s.getPoolTokens(), 1000, s.getMisery(), s.getShips(), new PlayerAdvances(owned),
                        s.getLastShipUpgradeTurn(), s.getMiseryReliefUsage()));
                var decision = policy.decide(close, actor, i);
                var finish = decision.finish();
                if (finish == null || !finish.getCommand().equals("buy-advance Z")) {
                    throw new IllegalStateException("Expected a quoted Middle Class finish, got " + finish);
                }
                var json = JsonKt.getJson();
                var data = json.createObjectNode().put("command", decision.command()).put("seed", i);
                data.set("observation", json.valueToTree(decision.observation()));
                data.set("finish", json.valueToTree(finish));
                System.out.println(data);
                return;
            }
            game = driver.submit(game, actor, policy.decide(state, actor, i).command());
        }
        throw new IllegalStateException("Did not reach the Purchase fixture");
    }
}
