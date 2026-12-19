import com.fasterxml.jackson.databind.JsonNode;
import dev.aragos.aor.GameView;
import dev.aragos.aor.Stage;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.SplittableRandom;
import java.util.TreeMap;

/** One matched four-seat deal per input line. Only the referee sees chance and terminal evidence. */
public final class PurchasePilot {
    private enum Arm { HARD, PURCHASE, ATTACK, BOTH, RULE, LEARNER }

    private static boolean offers(ReleasedHard.Decision work, String command) {
        return work.observation().getCandidates().stream().anyMatch(c -> command.equals(c.getCommand()));
    }

    private static boolean heldOut(ReleasedHard.Decision work) {
        return offers(work, "buy-advance I") && offers(work, "buy-advance R")
            || offers(work, "buy-advance E") && offers(work, "buy-advance V");
    }

    private static double finite(JsonNode value) {
        if (!value.isNumber() || !Double.isFinite(value.doubleValue()))
            throw new IllegalArgumentException("A model coefficient must be a finite number.");
        return value.doubleValue();
    }

    /** The trainer compares alternative minus incumbent features in lexicographic order. */
    record Model(Map<String, Double> weights, double threshold) {
        static Model parse(JsonNode node) {
            var weights = new TreeMap<String, Double>();
            var raw = node.required("weights");
            if (!raw.isObject()) throw new IllegalArgumentException("Expected a weights dictionary.");
            raw.properties().forEach(e -> weights.put(e.getKey(), finite(e.getValue())));
            return new Model(weights, finite(node.required("threshold")));
        }

        double gain(PurchaseOptions.Option option, PurchaseOptions.Option baseline) {
            double gain = 0;
            for (var entry : weights.entrySet()) {
                var key = entry.getKey();
                gain += entry.getValue() * (option.features().getOrDefault(key, 0.0)
                    - baseline.features().getOrDefault(key, 0.0));
            }
            if (!Double.isFinite(gain)) throw new IllegalStateException("Nonfinite purchase gain.");
            return gain;
        }

        String choose(List<PurchaseOptions.Option> options) {
            var baseline = options.getFirst();
            String selected = baseline.command();
            double best = threshold;
            for (var option : options.subList(1, options.size())) {
                double gain = gain(option, baseline);
                if (gain > best) {
                    best = gain;
                    selected = option.command();
                }
            }
            return selected;
        }
    }

    private static final Comparator<PurchaseOptions.Option> RULE =
        Comparator.comparingDouble(PurchaseOptions.Option::heuristic);

    /** Rival interventions depend only on the individual acting opponent's offered bids. */
    private static String thriftyBid(ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("buy-tokens")) return hard;
        int amount = Integer.parseInt(hard.substring("buy-tokens ".length()));
        for (int i = Math.max(0, amount - 3); i < amount; i++) {
            String candidate = "buy-tokens " + i;
            if (offers(work, candidate)) return candidate;
        }
        return hard;
    }

    private static final class Recurring implements CampaignArena.Controller {
        private final int focal;
        private final Arm arm;
        private final boolean factorial;
        private final boolean restricted;
        private final boolean rivals;
        private final Model model;
        private int opportunities;
        private int withheld;
        private int purchaseSwitches;
        private int attackSwitches;
        private int rivalSwitches;

        Recurring(JsonNode request, Arm arm) {
            focal = request.required("seat").intValue();
            this.arm = arm;
            factorial = request.required("stage").asText().equals("A");
            String group = request.required("group").asText();
            restricted = group.equals("choice") || group.equals("joint");
            rivals = group.equals("rival") || group.equals("joint");
            model = arm == Arm.LEARNER ? Model.parse(request.required("model")) : null;
        }

        @Override
        public String choose(int seat, ReleasedHard.Decision work, String hard) {
            if (seat != focal) {
                if (!rivals) return hard;
                String selected = thriftyBid(work, hard);
                if (!selected.equals(hard)) rivalSwitches++;
                return selected;
            }
            if (factorial && hard.equals("attack belgrade")
                    && offers(work, "attack seville")) {
                opportunities++;
                if (arm != Arm.ATTACK && arm != Arm.BOTH) return hard;
                attackSwitches++;
                return "attack seville";
            }
            if (!PurchaseOptions.hasChoice(work, hard)) return hard;
            boolean held = heldOut(work);
            if (held) withheld++;
            if (restricted && !held) return hard;
            opportunities++;
            String selected = switch (arm) {
                case HARD, ATTACK -> hard;
                case PURCHASE, BOTH -> hard.equals("buy-advance A") && offers(work, "buy-advance N")
                    ? "buy-advance N" : hard;
                case RULE -> Collections.max(PurchaseOptions.options(work, hard), RULE).command();
                case LEARNER -> model.choose(PurchaseOptions.options(work, hard));
            };
            if (!hard.equals(selected)) purchaseSwitches++;
            return selected;
        }

        Map<String, Object> receipt(Map<String, Object> outcome) {
            var result = new LinkedHashMap<String, Object>();
            result.put("win", outcome.get("winShare"));
            result.put("switches", purchaseSwitches + attackSwitches);
            result.put("opportunities", opportunities);
            result.put("withheld", withheld);
            result.put("purchaseSwitches", purchaseSwitches);
            result.put("attackSwitches", attackSwitches);
            result.put("rivalSwitches", rivalSwitches);
            result.put("digest", outcome.get("commandDigest"));
            result.put("discussion", outcome.get("discussionDigest"));
            result.put("score", outcome.get("score"));
            result.put("turns", outcome.get("turns"));
            return result;
        }
    }

    /** Public focal-seat outcomes at the first observed decision in each named phase. */
    private record Measurement(int advances, int cash, Integer misery, int markers) {
        static Measurement at(GameView view, int seat) {
            var self = view.getPlayers().get(seat);
            return new Measurement(self.getAdvances().size(), self.getCash(),
                self.getMisery().getValue(), self.getBoardMarkers());
        }
    }

    private record Origin(int turn, int epoch, boolean hadAN, List<PurchaseOptions.Option> offers) {}

    /** Select once, then revert to Hard for every actor for the rest of this game. */
    private static final class Branch implements CampaignArena.ForkController {
        private final int focal;
        private final int target;
        private final String forced;
        private final Long future;
        private Origin origin;
        private Measurement expansion;
        private Measurement nextBid;
        private int excluded;

        Branch(int focal, int target, String forced, Long future) {
            this.focal = focal;
            this.target = target;
            this.forced = forced;
            this.future = future;
        }

        @Override public boolean atOrigin() { return origin != null; }
        @Override public Long futureSeed() { return future; }

        @Override
        public String choose(int seat, ReleasedHard.Decision work, String hard) {
            if (seat != focal) return hard;
            var view = work.view();
            Integer turn = view.getTurnNumber();
            if (turn == null) return hard;
            if (origin != null) {
                if (expansion == null && turn == origin.turn()
                        && view.getStage() == Stage.EXPANSION)
                    expansion = Measurement.at(view, seat);
                if (nextBid == null && turn == origin.turn() + 1
                        && view.getStage() == Stage.TOKEN_PURCHASE)
                    nextBid = Measurement.at(view, seat);
                return hard;
            }
            if (turn < target || !PurchaseOptions.hasChoice(work, hard)) return hard;
            if (heldOut(work)) {
                excluded++;
                return hard;
            }
            origin = new Origin(turn, view.getCurrentEpoch(),
                offers(work, "buy-advance A") && offers(work, "buy-advance N"),
                PurchaseOptions.options(work, hard));
            if (forced == null) return hard;
            if (origin.offers().stream().noneMatch(o -> o.command().equals(forced)))
                throw new IllegalStateException("The forced purchase is missing from the repeated origin.");
            return forced;
        }
    }

    /** Hard and the best other rule action always enter. Draw up to two outsiders without replacement. */
    private static List<PurchaseOptions.Option> sample(Origin origin, long seed) {
        var offers = origin.offers();
        var rest = new ArrayList<>(offers.subList(1, offers.size()));
        var best = Collections.max(rest, RULE);
        rest.remove(best);
        var sample = new ArrayList<>(List.of(offers.getFirst(), best));
        var random = new SplittableRandom(seed);
        while (sample.size() < 4 && !rest.isEmpty()) sample.add(rest.remove(random.nextInt(rest.size())));
        return sample;
    }

    private static Map<String, Object> collect(CampaignArena arena, JsonNode request) throws Exception {
        int seat = request.required("seat").intValue();
        int target = request.required("targetTurn").intValue();
        var futures = request.required("futures");
        if (target < 1 || target > 8 || !futures.isArray() || futures.size() != 4)
            throw new IllegalArgumentException("Expected a target turn 1–8 and four chance seeds.");
        var streams = new HashSet<Long>();
        streams.add(request.required("seed").longValue() & ((1L << 48) - 1));
        for (var seed : futures) {
            // java.util.Random initializes from the low 48 bits.
            if (!seed.isIntegralNumber() || !seed.canConvertToLong()
                    || !streams.add(seed.longValue() & ((1L << 48) - 1)))
                throw new IllegalArgumentException("Future chance streams must have distinct 48-bit seeds.");
        }
        var prefix = new Branch(seat, target, null, null);
        var first = arena.play(request, prefix);
        var origin = prefix.origin;
        if (origin == null)
            return Map.of("options", List.of(), "turn", 0, "executions", 1, "excluded", prefix.excluded);

        var sampled = sample(origin, request.required("sampleSeed").longValue());
        var rows = new ArrayList<Map<String, Object>>();
        // Keep the selector's ordering even when the random draw produced a different order.
        for (var option : origin.offers()) {
            int index = sampled.indexOf(option);
            if (index < 0) continue;
            var outcomes = new ArrayList<Map<String, Object>>();
            double win = 0;
            for (var seed : futures) {
                var branch = new Branch(seat, target, option.command(), seed.longValue());
                var run = arena.play(request, branch);
                if (!origin.equals(branch.origin) || !first.get("originDigest").equals(run.get("originDigest")))
                    throw new IllegalStateException("Purchase prefix or observed choices changed between siblings.");
                win += (double) run.get("winShare");
                var evidence = new LinkedHashMap<String, Object>();
                evidence.put("win", run.get("winShare"));
                evidence.put("expansion", branch.expansion);
                evidence.put("nextBid", branch.nextBid);
                outcomes.add(evidence);
            }
            double inclusion = index < 2 ? 1 : Math.min(1, 2.0 / (origin.offers().size() - 2));
            rows.add(Map.of("command", option.command(), "features", option.features(),
                "heuristic", option.heuristic(), "inclusion", inclusion, "win", win / futures.size(),
                "outcomes", outcomes));
        }
        return Map.of("options", rows, "turn", origin.turn(), "epoch", origin.epoch(),
            "hadAN", origin.hadAN(), "offered", origin.offers().size(), "excluded", prefix.excluded,
            "prefix", first.get("originDigest"), "executions", 1 + rows.size() * futures.size());
    }

    private static Map<String, Object> play(CampaignArena arena, JsonNode request) throws Exception {
        var stage = request.required("stage").asText();
        if (stage.equals("B")) return collect(arena, request);
        var arms = switch (stage) {
            case "A" -> List.of(Arm.HARD, Arm.PURCHASE, Arm.ATTACK, Arm.BOTH);
            case "C" -> List.of(Arm.HARD, Arm.PURCHASE, Arm.RULE, Arm.LEARNER);
            case "probe" -> List.of(Arm.HARD);
            default -> throw new IllegalArgumentException("Unknown pilot stage " + stage);
        };
        var receipts = new LinkedHashMap<String, Object>();
        String initial = null;
        for (var arm : arms) {
            var policy = new Recurring(request, arm);
            var result = arena.play(request, policy);
            if (initial == null) initial = (String) result.get("initialDealDigest");
            if (!initial.equals(result.get("initialDealDigest")))
                throw new IllegalStateException("Matched arms have different opening deals.");
            receipts.put(arm.name().toLowerCase(Locale.ROOT), policy.receipt(result));
        }
        return Map.of("arms", receipts, "executions", arms.size());
    }

    public static void main(String[] args) throws Exception {
        var arena = new CampaignArena(4, Path.of(args[0]));
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            var request = CampaignArena.JSON.readTree(line);
            System.out.println(CampaignArena.JSON.writeValueAsString(play(arena, request)));
        }
    }
}
