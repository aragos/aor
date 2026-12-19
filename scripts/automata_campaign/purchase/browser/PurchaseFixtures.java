import com.fasterxml.jackson.databind.node.ObjectNode;
import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.PlannedAction;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

/** Export only seat-visible purchase inputs. All games continue with the released controller. */
public final class PurchaseFixtures implements CampaignArena.PurchaseController {
    private final PurchasePilot.Model model;
    private int game;
    private String version;

    private PurchaseFixtures(PurchasePilot.Model model) {
        this.model = model;
    }

    @Override
    public String choose(int seat, ReleasedHard.Decision work, String hard) {
        return hard;
    }

    @Override
    public String purchase(ReleasedHard.Decision work, String hard, int choiceSeed,
                           Function<List<PlannedAction>, ActivityPlanPreview> preview) {
        if (!PurchaseOptions.hasChoice(work, hard)) return hard;
        long start = System.nanoTime();
        var options = PurchaseOptions.options(work, hard);
        long split = System.nanoTime();
        var tree = PurchasePlanner.project(work, hard, preview);
        long end = System.nanoTime();
        var expected = Map.of("hard", hard, "fast", model.choose(options),
            "plan", PurchasePlanner.choose(tree, null).command(),
            "combined", PurchasePlanner.choose(tree, model).command());
        var packet = CampaignArena.JSON.createObjectNode();
        packet.put("seed", choiceSeed).put("policyVersion", version);
        packet.set("observation", CampaignArena.JSON.valueToTree(work.observation()));
        packet.set("finish", CampaignArena.JSON.valueToTree(work.finish()));
        System.out.println(CampaignArena.JSON.valueToTree(Map.of(
            "game", game, "job", packet, "options", options, "nodes", tree.nodes(),
            "fastProjectionMs", (split - start) / 1e6, "treeProjectionMs", (end - split) / 1e6,
            "expected", expected)));
        return hard;
    }

    /** Four warm-up deals, then one per verified four-player setup, rotating the focal seat. */
    public static void main(String[] args) throws Exception {
        var json = CampaignArena.JSON;
        var model = PurchasePilot.Model.parse(json.readTree(Path.of(args[0]).toFile()));
        var controller = new PurchaseFixtures(model);
        var arena = new CampaignArena(4, Path.of("web/public/assets/automata"));
        var openings = json.readTree(Path.of(args[1]).toFile()).required("openings")
            .valueStream().filter(row -> row.required("count").asInt() == 4).toList();
        if (openings.size() != 60) throw new IllegalStateException("Expected 60 four-player setups");
        for (int i = 0; i < openings.size() + 4; i++) {
            ObjectNode request = openings.get(i < 4 ? i : i - 4).deepCopy();
            controller.game = i;
            controller.version = request.required("activeVersion").asText();
            List<Integer> adopters = switch (controller.version) {
                case "aor-hard-2026-12-02-1" -> List.of();
                case "aor-hard-2026-12-07-1" -> List.of(0, 1, 2, 3);
                default -> throw new IllegalArgumentException("Unsupported four-player controller");
            };
            request.put("seed", 0x425257000000L + i).put("seat", i % 4);
            request.set("adopters", json.valueToTree(adopters));
            arena.play(request, controller);
        }
    }
}
