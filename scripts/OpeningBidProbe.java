import dev.aragos.aor.DieRoll;
import dev.aragos.aor.GameDriver;
import dev.aragos.aor.GameHeader;
import dev.aragos.aor.GameKt;
import dev.aragos.aor.GameView;
import dev.aragos.aor.InitialCardRule;
import dev.aragos.aor.JsonKt;
import dev.aragos.aor.MapRule;
import dev.aragos.aor.Player;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.Prompt;
import dev.aragos.aor.RuleOptions;
import dev.aragos.aor.SetupRandom;
import dev.aragos.aor.UndoPolicy;
import dev.aragos.aor.ai.BotModels;
import dev.aragos.aor.ai.BotObservations;
import dev.aragos.aor.ai.CheckpointPolicy;
import dev.aragos.aor.ai.MarketProfile;
import dev.aragos.aor.ai.PhaseInitiativePolicy;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.stream.IntStream;

/** November 21 market checkpoint openings under the current game authority. Emits one row per seat. */
class OpeningBidProbe {
    private static CheckpointPolicy policy(Path directory, int count) throws Exception {
        String file = switch (count) {
            case 3 -> "three-player-continuation-model.json";
            case 4, 5 -> "continuation-model.json";
            case 6 -> "broad-model.json";
            default -> throw new IllegalArgumentException("Hard supports three through six seats.");
        };
        var asset = JsonKt.getJson().readTree(directory.resolve(file).toFile());
        var weights = new HashMap<String, Double>();
        asset.required("weights").properties().forEach(entry ->
                weights.put(entry.getKey(), entry.getValue().doubleValue()));
        var model = BotModels.INSTANCE.fromSerializedWeights(weights, asset.required("schemaVersion").intValue());
        return new CheckpointPolicy(model, count, true, new MarketProfile());
    }

    private static SetupRandom authorityRandom(Random random) {
        return new SetupRandom() {
            public List<String> shuffle(List<String> cards) {
                var shuffled = new ArrayList<>(cards);
                Collections.shuffle(shuffled, random);
                return shuffled;
            }
            public List<DieRoll> roll(int amount) {
                return IntStream.range(0, amount).mapToObj(i -> new DieRoll(1 + random.nextInt(6))).toList();
            }
        };
    }

    private static void emit(int count, int deal, MapRule map, GameView view, PlayerId actor, String command) {
        var self = view.getPlayers().stream().filter(player -> player.getId().equals(actor)).findFirst().orElseThrow();
        var forecast = view.getExpansionForecast();
        System.out.printf("%d,%d,%s,%s,%d,%d,%d,%s%n", count, deal, map, self.getCapital(), self.getCash(),
                forecast.getPeacefulMarkets().size(), forecast.getContestedMarkets().size(), command);
    }

    private static void opening(CheckpointPolicy policy, int count, int deal, MapRule map) {
        var random = new Random(752188L + deal * 257L + count * 3L + map.ordinal());
        var driver = new GameDriver(authorityRandom(random));
        var seats = IntStream.rangeClosed(1, count)
                .mapToObj(i -> new Player(new PlayerId("p" + i), "Seat " + i)).toList();
        var header = new GameHeader(seats, seats.getFirst().getId(), GameKt.RULES_VERSION, GameKt.DATA_VERSION, 1, 1, 1);
        var rules = new RuleOptions(map == MapRule.EUROPEAN, InitialCardRule.ANY, false, map, false);
        var game = driver.create("opening-" + count + "-" + deal + "-" + map, header, Map.of(), rules, UndoPolicy.LINEAR_GAME);
        int bids = 0;
        for (int step = 0; step < 100 && bids < count; step++) {
            var state = game.state();
            var pending = game.getPendingBids();
            var actor = switch (state.prompts().getFirst()) {
                case Prompt.SinglePlayer single -> single.getPlayer();
                case Prompt.MultiPlayer many -> many.getPlayers().stream().filter(seat -> !pending.containsKey(seat))
                        .findFirst().orElseThrow();
                default -> throw new IllegalStateException("The authority must resolve the setup before an opening bid.");
            };
            var observation = BotObservations.INSTANCE.from(state, actor);
            var view = state.viewForDecision(actor);
            boolean buying = observation.getDecision().equals("buy-tokens");
            var initiative = buying ? PhaseInitiativePolicy.INSTANCE.project(view, actor, true) : null;
            var command = policy.choose(observation, initiative, null, random.nextInt());
            if (buying) {
                if (state.getTurnNumber() != 1) throw new IllegalStateException("Expected a turn-one token purchase.");
                emit(count, deal, map, view, actor, command);
                bids++;
            }
            game = driver.submit(game, actor, command);
        }
        if (bids != count) throw new IllegalStateException("The opening must produce one bid per seat.");
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1) throw new IllegalArgumentException("Supply the November 20 checkpoint asset directory.");
        System.out.println("count,deal,map,capital,cash,peacefulMarkets,contestedMarkets,command");
        for (int count = 3; count <= 6; count++) {
            var policy = policy(Path.of(args[0]), count);
            for (int deal = 0; deal < 12; deal++) {
                for (MapRule map : MapRule.values()) opening(policy, count, deal, map);
            }
        }
    }
}
