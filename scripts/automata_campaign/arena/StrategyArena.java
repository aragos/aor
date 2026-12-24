import com.fasterxml.jackson.databind.JsonNode;
import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.PlannedAction;
import dev.aragos.aor.PlayerId;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.management.ManagementFactory;
import java.lang.management.ThreadMXBean;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.SplittableRandom;
import java.util.function.Function;

/** Matched whole games, with an optional single-action intervention on one focal decision. */
public final class StrategyArena {
    private static final ThreadMXBean CPU = ManagementFactory.getThreadMXBean();
    private static final Set<String> FAMILIES =
        Set.of("bid", "expansion", "names", "purchase");
    private enum Roster { INCUMBENT, ADOPTING, MIXED, PRESSURE, COUNTER }
    private enum Purchase { HARD, LEARNER, GUARDED, ADAPTIVE, COMBINED, RULE, SHORT, LOCKED, BASKET }

    private static String family(String name) {
        if (!FAMILIES.contains(name) && !StrategyOptions.CARDS.contains(name)) throw new IllegalArgumentException("Unknown family " + name);
        return name;
    }

    private record Spec(Purchase purchase, Map<String, PurchasePilot.Model> policies) {
        static final Spec HARD = new Spec(Purchase.HARD, Map.of());
        static final Spec LEARNER = new Spec(Purchase.LEARNER, Map.of());

        static Spec parse(JsonNode node) {
            var purchase = Purchase.valueOf(node.required("purchase").asText().toUpperCase(Locale.ROOT));
            var policies = new HashMap<String, PurchasePilot.Model>();
            var raw = node.path("policies");
            if (!(raw.isMissingNode() || raw.isObject()))
                throw new IllegalArgumentException("Expected policy models by family.");
            raw.properties().forEach(e -> policies.put(family(e.getKey()), PurchasePilot.Model.parse(e.getValue())));
            if (policies.containsKey("purchase") && policies.containsKey("names")
                    || purchase != Purchase.HARD &&
                        (policies.containsKey("names") || policies.containsKey("purchase"))) {
                throw new IllegalArgumentException("Only one purchase evaluator can be active.");
            }
            return new Spec(purchase, Map.copyOf(policies));
        }

        PurchasePlanner.Choice buy(ReleasedHard.Decision work, String hard,
                                   Function<List<PlannedAction>, ActivityPlanPreview> preview,
                                   PurchasePilot.Model model) {
            return switch (purchase) {
                case HARD -> new PurchasePlanner.Choice(hard, 0);
                case LEARNER -> new PurchasePlanner.Choice(model.choose(PurchaseOptions.options(work, hard)), 0);
                case GUARDED, ADAPTIVE -> {
                    if (purchase == Purchase.ADAPTIVE && StrategyPurchase.danger(work))
                        yield PurchasePlanner.choose(work, hard, preview, model);
                    yield new PurchasePlanner.Choice(model.choose(StrategyPurchase.guarded(work, hard)), 0);
                }
                case COMBINED -> PurchasePlanner.choose(work, hard, preview, model);
                case RULE -> new PurchasePlanner.Choice(PurchaseOptions.options(work, hard).stream()
                    .max(Comparator.comparingDouble(PurchaseOptions.Option::heuristic)).orElseThrow().command(), 0);
                case SHORT, LOCKED, BASKET -> StrategyOptions.purchase(
                    purchase.name().toLowerCase(Locale.ROOT), work, hard, preview, model);
            };
        }
    }

    /** Only released quotes and already revealed bids enter the two fixed rival styles. */
    private static String rivalBid(ReleasedHard.Decision work, String hard, Roster roster) {
        int bid = Integer.parseInt(hard.substring("buy-tokens ".length()));
        if (bid < 0) return hard;
        var view = work.view();
        var offers = view.getTokenPurchaseOffers();
        if (roster == Roster.PRESSURE) {
            int less = offers.stream().mapToInt(q -> q.getAmount())
                .filter(n -> n >= 0 && n >= bid - 3 && n < bid).min().orElse(bid);
            return "buy-tokens " + less;
        }
        var past = view.getPastTokenPurchases();
        if (!past.isEmpty()) {
            var actor = new PlayerId(work.observation().getPlayerId());
            int floor = past.getLast().entrySet().stream()
                .filter(e -> !e.getKey().equals(actor) && e.getValue() > 0)
                .mapToInt(e -> e.getValue()).min().orElse(0);
            int target = floor - 1;
            if (target >= 0 && target < bid && target >= bid - 4
                    && offers.stream().anyMatch(q -> q.getAmount() == target)) {
                return "buy-tokens " + target;
            }
        }
        long reserve = view.getStabilizationCost() + 8;
        int raised = offers.stream().filter(q -> q.getCashAfter() >= reserve)
            .mapToInt(q -> q.getAmount()).filter(n -> n > bid && n <= bid + 4).max().orElse(bid);
        return "buy-tokens " + raised;
    }

    private record Probe(String family, int skip, long salt, StrategyPurchase.Focus focus) {
        static Probe parse(JsonNode node) {
            if (node == null || node.isNull()) return null;
            var skip = node.required("skip");
            var salt = node.required("salt");
            if (!skip.isInt() || skip.intValue() < 0 || !salt.isIntegralNumber() || !salt.canConvertToLong())
                throw new IllegalArgumentException("A sample requires a nonnegative skip and an integer salt.");
            var family = StrategyArena.family(node.required("family").asText());
            var focus = StrategyPurchase.Focus.valueOf(
                node.path("focus").asText("ordinary").toUpperCase(Locale.ROOT));
            if (!family.equals("purchase") && focus != StrategyPurchase.Focus.ORDINARY)
                throw new IllegalArgumentException("Only purchases support focused sampling.");
            return new Probe(family, skip.intValue(), salt.longValue(), focus);
        }
    }

    private record Sample(Map<String, Double> baseline, Map<String, Double> alternative,
                          String command, String other) {
        static Sample draw(List<PurchaseOptions.Option> options, String chosen, long salt) {
            var current = options.getFirst();
            var outsider = options.get(new SplittableRandom(salt).nextInt(1, options.size()));
            if (!current.command().equals(chosen) || outsider.command().equals(chosen))
                throw new IllegalStateException("Sample must compare the selected move with another offer.");
            return new Sample(current.features(), outsider.features(), chosen, outsider.command());
        }
    }

    private record Match(int count, int focal, Roster roster, Spec opponent,
                         PurchasePilot.Model model, Probe probe) {
        static Match parse(JsonNode request) {
            var roster = Roster.valueOf(request.required("roster").asText().toUpperCase(Locale.ROOT));
            var opponent = request.hasNonNull("opponent") ? Spec.parse(request.get("opponent"))
                : (roster == Roster.PRESSURE ? Spec.HARD : Spec.LEARNER);
            return new Match(request.required("count").intValue(), request.required("seat").intValue(),
                roster, opponent, PurchasePilot.Model.parse(request.required("model")),
                Probe.parse(request.get("sample")));
        }

        Spec rival(int seat) {
            return switch (roster) {
                case INCUMBENT, COUNTER -> Spec.HARD;
                case ADOPTING, PRESSURE -> opponent;
                case MIXED -> Math.floorMod(seat - focal, count) % 2 == 1 ? opponent : Spec.HARD;
            };
        }
    }

    /** All counters are observational. No action depends on elapsed time or another seat's input. */
    private static final class Controller implements CampaignArena.StrategyController {
        private final Match match;
        private final Spec focal;
        private final boolean force;
        private Sample sample;
        private int eligible;
        private int switches;
        private int opportunities;
        private int rivalSwitches;
        private long nodes;
        private long nanos;
        private long maxNanos;

        Controller(Match match, Spec focal, boolean force) {
            this.match = match;
            this.focal = focal;
            this.force = force;
        }

        @Override public boolean sampled() { return sample != null; }

        @Override
        public String choose(int seat, ReleasedHard.Decision work, String hard) {
            if (work.observation().getDecision().equals("play-cards")) return cards(seat, work, hard);
            String family = switch (work.observation().getDecision()) {
                case "buy-tokens" -> "bid";
                case "expand" -> "expansion";
                default -> null;
            };
            if (family == null) return hard;
            if (seat != match.focal && family.equals("bid") &&
                    (match.roster == Roster.PRESSURE || match.roster == Roster.COUNTER)) {
                String selected = rivalBid(work, hard, match.roster);
                if (!selected.equals(hard)) rivalSwitches++;
                return selected;
            }
            return decide(seat, family, work, hard, null, Set.of());
        }

        /**
         * Score each family against the same incumbent. Only a pass admits competing
         * families. Compare predicted win shares above their own tuned thresholds,
         * breaking exact ties by stable family and command order. Never chain overrides.
         */
        private String cards(int seat, ReleasedHard.Decision work, String hard) {
            boolean self = seat == match.focal;
            var spec = self ? focal : match.rival(seat);
            var probe = match.probe;
            boolean collecting = self && sample == null && probe != null
                && StrategyOptions.CARDS.contains(probe.family);
            long start = self ? System.nanoTime() : 0;
            boolean applicable = false;
            String selected = hard;
            double best = 0;
            for (var family : StrategyOptions.CARDS) {
                var model = spec.policies.get(family);
                if (model == null) continue;
                var slate = StrategyOptions.cards(family, work, hard);
                if (slate.size() < 2) continue;
                applicable = true;
                for (var option : slate.subList(1, slate.size())) {
                    double margin = model.gain(option, slate.getFirst()) - model.threshold();
                    if (margin > best) {
                        selected = option.command();
                        best = margin;
                    }
                }
            }
            if (!self) {
                if (!selected.equals(hard)) rivalSwitches++;
                return selected;
            }
            if (collecting) {
                // Intervene only when the background's actual choice belongs to this family.
                var slate = StrategyOptions.cards(probe.family, work, selected);
                if (slate.size() > 1) {
                    applicable = true;
                    if (eligible++ == probe.skip) {
                        sample = Sample.draw(slate, selected, probe.salt);
                        if (force) selected = sample.other;
                    }
                }
            }
            if (applicable) recordChoice(hard, selected, start);
            return selected;
        }

        @Override
        public String purchase(int seat, ReleasedHard.Decision work, String hard,
                               Set<String> publiclyDiscardedCards,
                               Function<List<PlannedAction>, ActivityPlanPreview> preview) {
            if (!PurchaseOptions.hasChoice(work, hard)) return hard;
            return decide(seat, "purchase", work, hard, preview, publiclyDiscardedCards);
        }

        private String decide(int seat, String family, ReleasedHard.Decision work, String hard,
                              Function<List<PlannedAction>, ActivityPlanPreview> preview,
                              Set<String> publicDiscards) {
            boolean self = seat == match.focal;
            var spec = self ? focal : match.rival(seat);
            var scorer = preview != null && spec.policies.containsKey("names") ? "names" : family;
            var model = spec.policies.get(scorer);
            var probe = match.probe;
            boolean collecting = self && probe != null && sample == null &&
                (family.equals(probe.family) || preview != null && probe.family.equals("names"));
            if (preview == null && model == null && !collecting) return hard;
            long start = self ? System.nanoTime() : 0;
            String selected = hard;
            if (preview != null && spec.purchase != Purchase.HARD) {
                var choice = spec.buy(work, hard, preview, match.model);
                selected = choice.command();
                if (self) nodes += choice.nodes();
            }
            boolean applicable = (model != null || collecting) && StrategyOptions.eligible(scorer, work, selected);
            if (applicable && model != null)
                selected = model.choose(StrategyOptions.options(scorer, work, selected, publicDiscards));
            if (!self) {
                if (!selected.equals(hard)) rivalSwitches++;
                return selected;
            }
            if (preview == null && !applicable) return hard;
            if (collecting && applicable && probe.focus.accepts(work)) {
                // Intervene relative to the actual background action, including earlier learned choices.
                var slate = StrategyOptions.options(probe.family, work, selected, publicDiscards);
                if (slate.size() > 1 && eligible++ == probe.skip) {
                    sample = Sample.draw(slate, selected, probe.salt);
                    if (force) selected = sample.other;
                }
            }
            recordChoice(hard, selected, start);
            return selected;
        }

        private void recordChoice(String hard, String selected, long start) {
            opportunities++;
            if (!selected.equals(hard)) switches++;
            long elapsed = System.nanoTime() - start;
            nanos += elapsed;
            maxNanos = Math.max(maxNanos, elapsed);
        }

        Map<String, Object> receipt(Map<String, Object> game) {
            var row = new LinkedHashMap<String, Object>();
            row.put("win", game.get("winShare"));
            row.put("switches", switches);
            row.put("opportunities", opportunities);
            row.put("rivalSwitches", rivalSwitches);
            row.put("digest", game.get("commandDigest"));
            row.put("discussion", game.get("discussionDigest"));
            row.put("steps", game.get("steps"));
            row.put("nanos", nanos);
            row.put("maxNanos", maxNanos);
            row.put("nodes", nodes);
            row.put("score", game.get("score"));
            row.put("turns", game.get("turns"));
            row.put("diagnostics", game.get("diagnostics"));
            return row;
        }
    }

    /** A valid match has one opening, one opponent roster and identical pre-intervention play. */
    private static final class Evidence {
        private final Map<String, Object> arms = new LinkedHashMap<>();
        private String opening;
        private Object unchanged;
        private Object origin;
        private Sample sample;

        void record(String name, Controller policy, Map<String, Object> game) {
            if (arms.isEmpty()) {
                opening = (String) game.get("initialDealDigest");
                origin = game.get("samplePrefix");
                sample = policy.sample;
            }
            if (!opening.equals(game.get("initialDealDigest")))
                throw new IllegalStateException("Matched opening deals diverged.");
            if (!Objects.equals(origin, game.get("samplePrefix")) || !Objects.equals(sample, policy.sample))
                throw new IllegalStateException("Different prefix, sealed answers or offers at the intervention.");
            if ((sample != null) != (origin != null))
                throw new IllegalStateException("Sample and referee prefix must occur together.");
            if (policy.switches == 0 || policy.match.probe != null && sample == null) {
                var result = List.of(game.get("commandDigest"), game.get("discussionDigest"),
                    game.get("scores"), game.get("winShare"), game.get("diagnostics"));
                if (unchanged == null) unchanged = result;
                if (!unchanged.equals(result))
                    throw new IllegalStateException("Unchanged focal play must reproduce the same game.");
            }
            arms.put(name, policy.receipt(game));
        }
    }

    private static long cpuTime() {
        return CPU.isCurrentThreadCpuTimeSupported() && CPU.isThreadCpuTimeEnabled()
            ? CPU.getCurrentThreadCpuTime() : -1;
    }

    static Map<String, Object> play(CampaignArena arena, JsonNode request) throws Exception {
        long start = cpuTime();
        var match = Match.parse(request);
        var arms = request.required("arms");
        if (!arms.isObject() || arms.isEmpty())
            throw new IllegalArgumentException("A strategy match requires at least one arm.");
        if (match.probe != null && (arms.size() != 1 || !arms.has("base")))
            throw new IllegalArgumentException("A sampled deal must specify only the base policy.");

        var evidence = new Evidence();
        for (var arm : arms.properties()) {
            var spec = Spec.parse(arm.getValue());
            var base = new Controller(match, spec, false);
            evidence.record(arm.getKey(), base, arena.play(request, base));
            if (match.probe != null) {
                var forced = new Controller(match, spec, true);
                evidence.record("alternative", forced, arena.play(request, forced));
            }
        }
        var result = new LinkedHashMap<String, Object>();
        result.put("seed", request.required("seed").longValue());
        result.put("executions", evidence.arms.size());
        result.put("arms", evidence.arms);
        if (match.probe != null) result.put("sample", evidence.sample);
        long end = cpuTime();
        result.put("cpuNanos", start < 0 || end < start ? null : end - start);
        return result;
    }

    public static void main(String[] args) throws Exception {
        var arenas = new HashMap<Integer, CampaignArena>();
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            var request = CampaignArena.JSON.readTree(line);
            int count = request.required("count").intValue();
            if (count < 3 || count > 6)
                throw new IllegalArgumentException("A strategy match requires three to six seats.");
            if (!arenas.containsKey(count)) arenas.put(count, new CampaignArena(count, Path.of(args[0])));
            System.out.println(CampaignArena.JSON.writeValueAsString(play(arenas.get(count), request)));
        }
    }
}
