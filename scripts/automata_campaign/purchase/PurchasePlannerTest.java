import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.PlannedAction;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

/** Check both scorers and real, independently replayed four-seat purchase sequences. */
public final class PurchasePlannerTest implements CampaignArena.PurchaseController {
    private final PurchasePilot.Model model;
    private int deep;
    private int unlocked;
    private int changed;
    private int jobs;
    private long elapsed;
    private int previews;

    private PurchasePlannerTest(PurchasePilot.Model model) {
        this.model = model;
    }

    private static void require(boolean valid, String message) {
        if (!valid) throw new AssertionError(message);
    }

    private static PurchasePlanner.Node edge(int parent, String action, double value) {
        String command = action.equals("pass") ? action : "buy-advance " + action;
        var option = new PurchaseOptions.Option(command, Map.of(
            action.equals("pass") ? "pass" : "discount", value), 0);
        return new PurchasePlanner.Node(parent, option, action.equals("pass") ? 0 : value);
    }

    private static void comparePrefixes() {
        var tree = new PurchasePlanner.Tree("buy-advance A", List.of(
            edge(-1, "A", 7), edge(-1, "N", 4), edge(-1, "pass", 1), edge(1, "O", 5)));
        require(PurchasePlanner.choose(tree, null).command().equals("buy-advance N"),
            "The projected second advance should make N the best first step");
        var model = new PurchasePilot.Model(Map.of("pass", 3.0, "discount", 1.0), 0);
        require(PurchasePlanner.choose(tree, model).command().equals(tree.hard()),
            "Account for passing at each step to avoid favoring an extra purchase");
    }

    private static void thresholdOnFirstMove() {
        var tree = new PurchasePlanner.Tree("buy-advance A", List.of(
            edge(-1, "A", 1), edge(-1, "N", 2), edge(-1, "pass", 1), edge(1, "O", 3)));
        var model = new PurchasePilot.Model(Map.of("discount", 1.0), 4);
        require(PurchasePlanner.choose(tree, model).command().equals(tree.hard()),
            "A tied threshold must preserve the incumbent");
    }

    @Override
    public String choose(int seat, ReleasedHard.Decision work, String hard) {
        return hard;
    }

    @Override
    public String purchase(ReleasedHard.Decision work, String hard, int seed,
                           Function<List<PlannedAction>, ActivityPlanPreview> preview) {
        previews = 0;
        long start = System.nanoTime();
        var tree = PurchasePlanner.project(work, hard, actions -> {
            require(++previews <= 8, "Preview budget exceeded");
            return preview.apply(actions);
        });
        var choice = PurchasePlanner.choose(tree, model);
        elapsed += System.nanoTime() - start;
        jobs++;
        require(choice.nodes() <= 64, "Search budget exceeded");
        require(work.observation().getCandidates().stream()
            .anyMatch(c -> c.getCommand().equals(choice.command())), "Selected an unoffered action");
        if (!choice.command().equals(hard)) changed++;
        checkQuotes(work, tree, preview);
        return choice.command();
    }

    private void checkQuotes(ReleasedHard.Decision work, PurchasePlanner.Tree tree,
                             Function<List<PlannedAction>, ActivityPlanPreview> preview) {
        var paths = new ArrayList<List<PlannedAction>>();
        for (var node : tree.nodes()) {
            var command = node.option().command();
            var prefix = new ArrayList<PlannedAction>();
            if (node.parent() >= 0) prefix.addAll(paths.get(node.parent()));
            prefix.add(new PlannedAction("purchase-advances", command));
            paths.add(prefix);
            require(prefix.size() <= 3, "Excessive search depth");
            if (command.equals("pass")) continue;
            var result = preview.apply(prefix);
            require(result.getEffects().size() == prefix.size(), "Truncated purchase sequence");
            var quote = result.getEffects().getLast().getAdvanceQuote();
            require(quote.getPrice() == node.option().features().get("cashCost"),
                "A follow-up offer used a stale price");
            if (prefix.size() == 3) deep++;
            if (work.observation().getCandidates().stream()
                    .noneMatch(c -> command.equals(c.getCommand()))) unlocked++;
        }
    }

    public static void main(String[] args) throws Exception {
        comparePrefixes();
        thresholdOnFirstMove();
        var learner = args.length == 0 ? new PurchasePilot.Model(Map.of("discount", 1.0), 0)
            : PurchasePilot.Model.parse(CampaignArena.JSON.readTree(Path.of(args[0]).toFile()));
        var arena = new CampaignArena(4, Path.of("web/public/assets/automata"));
        for (boolean learned : List.of(false, true)) {
            var controller = new PurchasePlannerTest(learned ? learner : null);
            for (int i = 0; i < 4; i++) {
                var request = CampaignArena.JSON.valueToTree(Map.of(
                    "seed", 58100 + i, "count", 4, "seat", i, "adopters", List.of(),
                    "map", i % 2 == 0 ? "standard" : "european", "drawThree", i >= 2,
                    "deckModification", i >= 2, "immediateMasterArtDiscard", i % 3 == 0,
                    "initialCard", i == 1 ? "commodity-only" : "any", "trace", true));
                arena.play(request, controller);
            }
            require(controller.deep > 0, "No depth-three sequences observed");
            require(controller.unlocked > 0, "No new legal follow-up purchases observed");
            require(controller.changed > 0, "Planner never changed the incumbent move");
            System.out.printf("learned=%s jobs=%d changed=%d depth3=%d newlyOffered=%d meanMs=%.2f%n",
                learned, controller.jobs, controller.changed, controller.deep, controller.unlocked,
                controller.elapsed * 1e-6 / controller.jobs);
        }
    }
}
