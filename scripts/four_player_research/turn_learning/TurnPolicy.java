import com.fasterxml.jackson.databind.JsonNode;
import dev.aragos.aor.GameView;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.ScoreView;
import dev.aragos.aor.ai.BotObservation;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;

/** The gate sees only the focal seat's authorized pre-reveal view, own hand and released command. */
final class TurnPolicy {
    private static final Set<String> FEATURES = Set.of("turn", "epoch", "cash", "scoreMargin",
        "hardBid", "deltaBid", "targetCount", "peacefulCount", "contestedCount", "stockMarkers", "deckRemaining");

    private record Stump(Boolean constant, String feature, String op, double threshold) {
        static Stump read(JsonNode node) {
            if (node.isObject() && node.size() == 1 && node.path("constant").isBoolean()) {
                return new Stump(node.get("constant").booleanValue(), null, null, 0);
            }
            String feature = node.path("feature").asText(), op = node.path("op").asText();
            var threshold = node.path("threshold");
            if (!node.isObject() || node.size() != 3 || !FEATURES.contains(feature) || !Set.of("le", "gt").contains(op)
                || !threshold.isNumber() || !Double.isFinite(threshold.doubleValue())) {
                throw new IllegalArgumentException("Invalid learned turn-gate predicate: " + node);
            }
            return new Stump(null, feature, op, threshold.doubleValue());
        }

        boolean enabled(Map<String, Integer> context) {
            if (constant != null) return constant;
            return op.equals("le") ? context.get(feature) <= threshold : context.get(feature) > threshold;
        }
    }

    private final String configuration;
    private final boolean bids, follow;
    private final Integer targetTurn;
    private final Stump bidGate, followGate;
    private final List<Map<String,Object>> activations = new ArrayList<>();
    private final Map<String,Integer> completedCounts = new TreeMap<>();
    private final Map<String,Integer> gateCounts = new TreeMap<>();
    private FourPlayerPlan plan;
    private int currentTurn;
    private Map<String,Integer> targetContext;
    private String targetPrefix;
    private boolean observe;

    TurnPolicy(JsonNode request, String configuration, boolean bids, boolean follow) {
        this.configuration = configuration;
        this.bids = bids;
        this.follow = follow;
        if (request.has("targetTurn") == request.has("gate")) {
            throw new IllegalArgumentException("Specify exactly one of targetTurn or gate.");
        }
        if (request.has("targetTurn")) {
            var target = request.required("targetTurn");
            if (!target.isInt() || target.intValue() < 1) throw new IllegalArgumentException("targetTurn must be positive");
            targetTurn = target.intValue();
            bidGate = followGate = new Stump(true, null, null, 0);
        } else {
            targetTurn = null;
            var gate = request.required("gate");
            if (gate.size() != 2) throw new IllegalArgumentException("gate requires bid and follow predicates");
            bidGate = Stump.read(gate.required("bid"));
            followGate = Stump.read(gate.required("follow"));
        }
    }

    void begin(GameView view, BotObservation observation, String hard) {
        int turn = Objects.requireNonNull(view.getTurnNumber(), "A sealed token purchase requires a turn.");
        if (turn <= currentTurn) throw new IllegalStateException("The focal seat must receive only one bid per turn.");
        currentTurn = turn;
        if (plan != null) plan.metrics().forEach((k, n) -> completedCounts.merge(k, n, Integer::sum));
        plan = null;
        observe = targetTurn == null || turn == targetTurn;
        if (!observe) return;

        var shadow = new FourPlayerPlan(configuration, true, true);
        String proposal = shadow.choose(view, observation, hard);
        var actor = new PlayerId(observation.getPlayerId());
        var self = view.getPlayers().stream().filter(p -> actor.equals(p.getId())).findFirst().orElseThrow();
        var ownScore = view.getScores().stream().filter(s -> actor.equals(s.getPlayer())).findFirst().orElseThrow();
        // A player in Chaos can lack a numeric score. Encode no live comparison as neutral.
        int own = ownScore.getTotal() == null ? 0 : ownScore.getTotal();
        int top = view.getScores().stream().filter(s -> !actor.equals(s.getPlayer())).map(ScoreView::getTotal)
            .filter(Objects::nonNull).max(Integer::compareTo).orElse(own);
        var forecast = view.getExpansionForecast();
        int hardBid = amount(hard);
        var context = Map.ofEntries(Map.entry("turn",turn), Map.entry("epoch",view.getCurrentEpoch()),
            Map.entry("cash",self.getCash()), Map.entry("scoreMargin",ownScore.getTotal() == null ? 0 : own - top),
            Map.entry("hardBid",hardBid), Map.entry("deltaBid",amount(proposal) - hardBid),
            Map.entry("targetCount",shadow.plannedDestinations().size()),
            Map.entry("peacefulCount",forecast == null ? 0 : forecast.getPeacefulMarkets().size()),
            Map.entry("contestedCount",forecast == null ? 0 : forecast.getContestedMarkets().size()),
            Map.entry("stockMarkers",self.getStockMarkers()), Map.entry("deckRemaining",view.getDeckRemaining()));
        boolean applyBid = bids && bidGate.enabled(context);
        boolean applyFollow = follow && followGate.enabled(context);
        gateCounts.merge((applyBid ? "1" : "0") + (applyFollow ? "1" : "0"), 1, Integer::sum);
        var row = new LinkedHashMap<String,Object>();
        row.put("turn",turn);
        row.put("context",context);
        row.put("bidEnabled",applyBid);
        row.put("followEnabled",applyFollow);
        activations.add(row);
        if (targetTurn != null) targetContext = context;
        // Separate scratch preview and applied controller. The applied turn starts at this same bid.
        if (applyBid || applyFollow) plan = new FourPlayerPlan(configuration, applyBid, applyFollow);
    }

    boolean isObservedBid() { return observe; }

    void recordPrefix(String digest) {
        activations.getLast().put("preDigest",digest);
        if (targetTurn != null) targetPrefix = digest;
    }

    private static int amount(String command) {
        if (!command.startsWith("buy-tokens ")) throw new IllegalArgumentException("Expected a sealed token purchase");
        return Integer.parseInt(command.substring("buy-tokens ".length()));
    }

    String choose(GameView view, BotObservation observation, String hard) {
        if (plan == null || !Objects.equals(view.getTurnNumber(), currentTurn)) return hard;
        return plan.choose(view, observation, hard);
    }

    List<String> destinations() { return plan == null ? List.of() : List.copyOf(plan.plannedDestinations()); }

    void writeReceipt(Map<String,Object> result) {
        var counts = new TreeMap<>(completedCounts);
        if (plan != null) plan.metrics().forEach((k, n) -> counts.merge(k, n, Integer::sum));
        result.put("planMetrics",counts);
        result.put("targetTurn",targetTurn);
        result.put("turnContext",targetContext);
        result.put("targetPrefix",targetPrefix);
        result.put("turnGates",activations);
        result.put("gateCounts",gateCounts);
    }
}
