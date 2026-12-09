import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** The ablation gate is determined from two actual commands on the identical seat-visible packet. */
final class FloorPolicy {
    private final String arm;
    private final boolean diagnostic;
    private final List<Map<String,Object>> bids = new ArrayList<>();
    private int observed, active, changedHere, changedElsewhere, fullHere, fullElsewhere, nonBidChecks;

    FloorPolicy(String arm, boolean diagnostic) {
        if (!List.of("HARD","FULL","NO_FLOOR","FULL_AT_FLOOR").contains(arm)) {
            throw new IllegalArgumentException("Unrecognized floor ablation arm " + arm);
        }
        this.arm = arm;
        this.diagnostic = diagnostic;
    }

    String select(FloorDisabledHard off, ReleasedHard.Decision work, String proposed, int seed) {
        String hard = work.command();
        if (!work.observation().getDecision().equals("buy-tokens")) {
            if (!proposed.equals(hard)) throw new IllegalStateException("Bid-only planner changed a non-bid");
            if (diagnostic) {
                if (!off.choose(work, seed).equals(hard)) throw new IllegalStateException("Flag altered a non-bid");
                nonBidChecks++;
            }
            return hard;
        }
        String noFloor = off.choose(work, seed);
        boolean actual = !hard.equals(noFloor);
        if (actual && (!hard.equals("buy-tokens 30") || parse(noFloor) >= 30))
            throw new IllegalStateException("Unexpected production late-floor decision difference");
        String selected = switch (arm) {
            case "HARD" -> hard;
            case "FULL" -> proposed;
            case "NO_FLOOR" -> noFloor;
            case "FULL_AT_FLOOR" -> actual ? proposed : hard;
            default -> throw new IllegalStateException("Missing arm");
        };
        observed++;
        if (actual) active++;
        if (!proposed.equals(hard)) {
            if (actual) fullHere++;
            else fullElsewhere++;
        }
        if (!selected.equals(hard)) {
            if (actual) changedHere++;
            else changedElsewhere++;
        }
        if (diagnostic) bids.add(Map.of("hard",parse(hard),"off",parse(noFloor),"full",parse(proposed),
                                        "selected",parse(selected),"turn",work.view().getTurnNumber(),"seed",seed));
        return selected;
    }

    private static int parse(String command) { return Integer.parseInt(command.substring("buy-tokens ".length())); }

    void receipt(Map<String,Object> row) {
        row.put("arm",arm);
        row.put("floorMetrics",Map.of("observedBids",observed,"actualFloor",active,"fullChangesAtFloor",fullHere,
            "fullChangesOutsideFloor",fullElsewhere,"changesAtFloor",changedHere,"changesOutsideFloor",changedElsewhere));
        if (diagnostic) {
            row.put("bidTrace",bids);
            row.put("nonBidParity",nonBidChecks);
        }
    }
}
