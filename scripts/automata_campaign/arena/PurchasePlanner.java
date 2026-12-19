import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.LegalChoices;
import dev.aragos.aor.MiseryRules;
import dev.aragos.aor.MiseryStep;
import dev.aragos.aor.PlanBoundary;
import dev.aragos.aor.PlannedAction;
import dev.aragos.aor.PlayerEconomy;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.ai.BotObservations;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

/** Depth-three offline purchase search. Its only continuation input is the owner's plan preview. */
final class PurchasePlanner {
    private static final int LIMIT = 64;
    private static final int WIDTH = 4;
    private static final String DECISION = "purchase-advances";
    private static final PurchaseOptions.Option STOP =
        new PurchaseOptions.Option("pass", Map.of("pass", 1.0), 0);

    /** Parent is an earlier index in this tree or -1 for actions offered at the actual decision. */
    record Node(int parent, PurchaseOptions.Option option, double value) {}
    record Tree(String hard, List<Node> nodes) {}
    record Choice(String command, int nodes) {}
    enum Search { FULL, TWO_PURCHASES, ROOT_OFFERS_ONLY }

    static Choice choose(ReleasedHard.Decision work, String hard,
                         Function<List<PlannedAction>, ActivityPlanPreview> preview,
                         PurchasePilot.Model model) {
        return choose(project(work, hard, preview), model);
    }

    /**
     * Both scorers use the exact same projected alternatives. The stopping option costs zero
     * after every purchase. Accumulated pass-relative learner gains are a search heuristic,
     * not an estimate of the probability of winning a whole sequence.
     */
    static Choice choose(Tree tree, PurchasePilot.Model model) {
        int size = tree.nodes().size();
        var first = new String[size];
        var values = new double[size];
        double incumbent = Double.NEGATIVE_INFINITY;
        double alternative = Double.NEGATIVE_INFINITY;
        String command = tree.hard();
        for (int i = 0; i < size; i++) {
            var node = tree.nodes().get(i);
            int parent = node.parent();
            first[i] = parent < 0 ? node.option().command() : first[parent];
            double delta = model == null ? node.value() : model.gain(node.option(), STOP);
            values[i] = parent < 0 ? delta : values[parent] + delta;
            if (first[i].equals(tree.hard())) {
                incumbent = Math.max(incumbent, values[i]);
            } else if (values[i] > alternative) {
                alternative = values[i];
                command = first[i];
            }
        }
        double margin = model == null ? 0 : model.threshold();
        return new Choice(alternative > incumbent + margin ? command : tree.hard(), size);
    }

    /** Every alternative at the root is preserved. A subsequent purchase requires a fresh quote. */
    static Tree project(ReleasedHard.Decision work, String hard,
                        Function<List<PlannedAction>, ActivityPlanPreview> preview) {
        return project(work, hard, preview, Search.FULL);
    }

    static Tree project(ReleasedHard.Decision work, String hard,
                        Function<List<PlannedAction>, ActivityPlanPreview> preview, Search mode) {
        if (!PurchaseOptions.hasChoice(work, hard)) return new Tree(hard, List.of());
        var search = new PurchasePlanner(work, hard, preview, mode);
        var roots = search.slate(work, hard, -1);
        search.offered.put(-1, work.observation().getCandidates().stream()
            .map(c -> c.getCommand()).collect(Collectors.toUnmodifiableSet()));
        search.nodes.addAll(roots);
        int second = search.nodes.size() + (LIMIT - search.nodes.size()) / 2;
        int start = search.nodes.size();
        search.expand(0, second);
        if (mode != Search.TWO_PURCHASES) search.expand(start, LIMIT);
        return new Tree(hard, List.copyOf(search.nodes));
    }

    private final PlayerId actor;
    private final String rules;
    private final String hard;
    private final Search mode;
    private final Function<List<PlannedAction>, ActivityPlanPreview> preview;
    private final List<Node> nodes = new ArrayList<>(LIMIT);
    private final Map<Integer, Set<String>> offered = new HashMap<>();

    private PurchasePlanner(ReleasedHard.Decision work, String hard,
                            Function<List<PlannedAction>, ActivityPlanPreview> preview, Search mode) {
        this.mode = mode;
        this.actor = new PlayerId(work.observation().getPlayerId());
        this.rules = work.observation().getRulesVersion();
        this.hard = hard;
        this.preview = preview;
    }

    /** Expansion order preserves Hard's branch and includes alternatives that open new purchases. */
    private void expand(int start, int limit) {
        var parents = new ArrayList<Integer>();
        for (int i = start; i < nodes.size(); i++) {
            var option = nodes.get(i).option();
            if (!option.command().equals("pass") && option.features().get("chaos") == 0) {
                parents.add(i);
            }
        }
        if (parents.isEmpty()) return;
        parents.sort(Comparator.comparingDouble((Integer i) -> nodes.get(i).value()).reversed());
        var selected = new LinkedHashSet<Integer>();
        parents.stream().filter(i -> first(i).equals(hard)).findFirst().ifPresent(selected::add);
        parents.stream().max(Comparator.comparingDouble(i -> nodes.get(i).option().heuristic()))
            .ifPresent(selected::add);
        for (int i : parents) {
            if (selected.size() >= WIDTH) break;
            selected.add(i);
        }

        // Allocate before scoring. Unused places carry forward to narrower or later branches.
        int remaining = selected.size();
        for (int parent : selected) {
            int quota = Math.ceilDiv(limit - nodes.size(), remaining--);
            nodes.addAll(children(parent, quota));
        }
    }

    private String first(int index) {
        while (nodes.get(index).parent() >= 0) index = nodes.get(index).parent();
        return nodes.get(index).option().command();
    }

    private List<Node> children(int parent, int quota) {
        var actions = new ArrayList<PlannedAction>(2);
        for (int i = parent; i >= 0; i = nodes.get(i).parent()) {
            actions.addFirst(new PlannedAction(DECISION, nodes.get(i).option().command()));
        }
        var next = preview.apply(List.copyOf(actions));
        if (next.getBoundary() == PlanBoundary.INVALID || next.getEffects().size() != actions.size()) {
            throw new IllegalStateException("Offered purchase prefix failed preview: " + actions);
        }
        if (next.getBoundary() != PlanBoundary.INCOMPLETE || !DECISION.equals(next.getDecision())) {
            return List.of();
        }
        var commands = next.getChoices().getCommands();
        offered.put(parent, Set.copyOf(commands));
        var earlier = offered.get(nodes.get(parent).parent());
        var choices = new ArrayList<String>();
        choices.add("pass");
        var discounts = next.getGame().getAdvanceOffers().stream().collect(Collectors.toMap(
            o -> "buy-advance " + o.getAdvance().getLetter(), o -> o.getPriceBreakdown().getEffectiveDiscount()));
        commands.stream().filter(c -> c.startsWith("buy-advance "))
            .filter(c -> mode != Search.ROOT_OFFERS_ONLY || offered.get(-1).contains(c))
            .sorted(Comparator.comparing((String c) -> earlier.contains(c))
                .thenComparing(Comparator.comparingInt((String c) -> discounts.get(c)).reversed())
                .thenComparing(c -> c))
            .limit(quota).forEach(choices::add);
        if (choices.size() == 1) return List.of();
        var observation = BotObservations.INSTANCE.from(next.getGame(),
            new LegalChoices(choices, null, null), actor, DECISION, rules);
        var work = new ReleasedHard.Decision(next.getGame(), observation, null, null, Map.of(), "pass");
        return slate(work, "pass", parent);
    }

    private List<Node> slate(ReleasedHard.Decision work, String incumbent, int parent) {
        var options = PurchaseOptions.options(work, incumbent);
        var view = work.view();
        var cash = work.observation().getAvailableCash();
        var reserve = view.getStabilizationCost();
        var quotes = view.getAdvanceOffers().stream().collect(Collectors.toMap(
            offer -> "buy-advance " + offer.getAdvance().getLetter(), offer -> offer.getPriceBreakdown()));
        var result = new ArrayList<Node>();
        for (var option : options) {
            if (option.command().equals("pass")) {
                if (parent < 0) result.add(new Node(parent, option, 0));
                continue;
            }
            var quote = quotes.get(option.command());
            if (quote.getMiseryAfter() == MiseryStep.CHAOS && !option.command().equals(incumbent)) {
                continue;
            }
            long after = quote.getAdvance() == AdvanceId.MIDDLE_CLASS
                ? PlayerEconomy.INSTANCE.stabilizationCost(view.getHand().size(), true) : reserve;
            // Printed points minus price, plus the change in current income and end-of-purchase
            // cash/misery costs. Hold expansion and elective relief fixed over this comparison.
            double value = quote.getEffectiveDiscount() + option.features().get("income")
                + burden(quote.getMiseryBefore(), cash, reserve)
                - burden(quote.getMiseryAfter(), cash - quote.getPrice(), after);
            result.add(new Node(parent, option, value));
        }
        return result;
    }

    /** Pay stabilization from cash when possible, otherwise use the engine's actual debt steps. */
    private static long burden(MiseryStep misery, int cash, long reserve) {
        if (cash < reserve) {
            misery = MiseryRules.INSTANCE.payDebt(misery, reserve);
            reserve = 0;
        }
        return misery == MiseryStep.CHAOS ? 10_000 : misery.getValue() + reserve;
    }
}
