import com.fasterxml.jackson.databind.JsonNode;
import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.PlannedAction;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;

/** One independent matched deal per line, using the four-seat pilot model without refitting. */
public final class PurchaseStudy {
    private enum Arm { HARD, LEARNER, PLAN, COMBINED }
    private enum Roster { INCUMBENT, ADOPTING, MIXED, COUNTER }

    /** An unseen opponent buys up to two extra tokens whenever those bids are available. */
    private static String counterBid(ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("buy-tokens")) return hard;
        int bid = Integer.parseInt(hard.substring("buy-tokens ".length()));
        for (int extra = 2; extra > 0; extra--) {
            String command = "buy-tokens " + (bid + extra);
            if (work.observation().getCandidates().stream().anyMatch(c -> c.getCommand().equals(command)))
                return command;
        }
        return hard;
    }

    /** Each seat makes decisions only from its own work packet. Timings never affect play. */
    private static final class Controller implements CampaignArena.PurchaseController {
        private final Arm arm;
        private final Roster roster;
        private final int count;
        private final int focal;
        private final PurchasePilot.Model model;
        private int opportunities;
        private int switches;
        private int rivalSwitches;
        private long nodes;
        private long nanos;
        private long maxNanos;

        Controller(Arm arm, Roster roster, int count, int focal, PurchasePilot.Model model) {
            this.arm = arm;
            this.roster = roster;
            this.count = count;
            this.focal = focal;
            this.model = model;
        }

        @Override
        public String choose(int seat, ReleasedHard.Decision work, String hard) {
            if (seat == focal) return hard;
            // Alternate by cyclic distance, starting with an adopter immediately after the focal seat.
            boolean adopting = roster == Roster.ADOPTING ||
                (roster == Roster.MIXED && Math.floorMod(seat - focal, count) % 2 == 1);
            String selected = hard;
            if (adopting && PurchaseOptions.hasChoice(work, hard)) {
                selected = model.choose(PurchaseOptions.options(work, hard));
            } else if (roster == Roster.COUNTER) {
                selected = counterBid(work, hard);
            }
            if (!selected.equals(hard)) rivalSwitches++;
            return selected;
        }

        @Override
        public String purchase(ReleasedHard.Decision work, String hard, int choiceSeed,
                               Function<List<PlannedAction>, ActivityPlanPreview> preview) {
            if (!PurchaseOptions.hasChoice(work, hard)) return hard;
            opportunities++;
            if (arm == Arm.HARD) return hard;
            long start = System.nanoTime();
            String selected;
            if (arm == Arm.LEARNER) {
                selected = model.choose(PurchaseOptions.options(work, hard));
            } else {
                var plan = PurchasePlanner.choose(work, hard, preview, arm == Arm.COMBINED ? model : null);
                nodes += plan.nodes();
                selected = plan.command();
            }
            long elapsed = System.nanoTime() - start;
            nanos += elapsed;
            maxNanos = Math.max(maxNanos, elapsed);
            if (!selected.equals(hard)) switches++;
            return selected;
        }

        /** Timings cover additional eligible focal purchase work on this JVM, excluding baseline selection. */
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
            return row;
        }
    }

    private static void verifyPair(Map<String, Object> reference, Map<String, Object> game, int switches) {
        if (!reference.get("initialDealDigest").equals(game.get("initialDealDigest")))
            throw new IllegalStateException("Matched arms have different initial deals.");
        if (switches != 0) return;
        for (String field : List.of("commandDigest", "discussionDigest", "scores", "winShare")) {
            if (!Objects.equals(reference.get(field), game.get(field)))
                throw new IllegalStateException("Unchanged focal policy diverged on " + field);
        }
    }

    private static Map<String, Object> play(CampaignArena arena, JsonNode request) throws Exception {
        var arms = switch (request.required("stage").asText()) {
            case "risk", "final" -> List.of(Arm.HARD, Arm.LEARNER);
            case "planning" -> List.of(Arm.HARD, Arm.LEARNER, Arm.PLAN, Arm.COMBINED);
            default -> throw new IllegalArgumentException("Expected a risk, final or planning deal.");
        };
        var roster = Roster.valueOf(request.required("roster").asText().toUpperCase(Locale.ROOT));
        var model = PurchasePilot.Model.parse(request.required("model"));
        int count = request.required("count").intValue();
        int focal = request.required("seat").intValue();
        var receipts = new LinkedHashMap<String, Object>();
        Map<String, Object> reference = null;
        for (var arm : arms) {
            var controller = new Controller(arm, roster, count, focal, model);
            var game = arena.play(request, controller);
            if (arm == Arm.HARD) reference = game;
            else verifyPair(reference, game, controller.switches);
            receipts.put(arm.name().toLowerCase(Locale.ROOT), controller.receipt(game));
        }
        return Map.of("arms", receipts, "executions", receipts.size());
    }

    public static void main(String[] args) throws Exception {
        var arenas = new HashMap<Integer, CampaignArena>();
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            var request = CampaignArena.JSON.readTree(line);
            int count = request.required("count").intValue();
            if (count < 3 || count > 6)
                throw new IllegalArgumentException("A purchase study needs three to six seats.");
            if (!arenas.containsKey(count)) arenas.put(count, new CampaignArena(count, Path.of(args[0])));
            System.out.println(CampaignArena.JSON.writeValueAsString(play(arenas.get(count), request)));
        }
    }
}
