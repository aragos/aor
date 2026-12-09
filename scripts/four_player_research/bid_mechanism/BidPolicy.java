import dev.aragos.aor.GameView;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.ai.BotObservation;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** All changes apply only at the focal seat's own pre-reveal token purchase. */
final class BidPolicy {
    private final String arm;
    private final boolean trace;
    private int bids, up, down, upwardAmount, downwardAmount, capWindows;
    private final List<Map<String,Object>> diagnostics = new ArrayList<>();

    BidPolicy(String arm, boolean trace) {
        if (!List.of("HARD","FULL","DOWN","UP","CAP").contains(arm)) {
            throw new IllegalArgumentException("Unrecognized bid mechanism arm " + arm);
        }
        this.arm = arm;
        this.trace = trace;
    }

    String choose(GameView view, BotObservation observation, String hard, String proposed) {
        if (!observation.getDecision().equals("buy-tokens")) {
            if (!hard.equals(proposed)) throw new IllegalStateException("Bid-only plan changed a nonbid");
            return hard;
        }
        int ordinary = parse(hard), dynamic = parse(proposed);
        var actor = new PlayerId(observation.getPlayerId());
        var self = view.getPlayers().stream().filter(p -> p.getId().equals(actor)).findFirst().orElseThrow();
        boolean cap = ordinary >= 30 && view.getTurnNumber() >= 4 && self.getCash() >= 50
            && self.getStockTokens() >= 30
            && observation.getCandidates().stream().anyMatch(q -> q.getCommand().equals("buy-tokens 24"));
        int selected = switch (arm) {
            case "HARD" -> ordinary;
            case "FULL" -> dynamic;
            case "DOWN" -> Math.min(dynamic, ordinary);
            case "UP" -> Math.max(dynamic, ordinary);
            case "CAP" -> cap ? 24 : ordinary;
            default -> throw new IllegalStateException("Missing arm implementation");
        };
        bids++;
        if (cap) capWindows++;
        if (selected > ordinary) { up++; upwardAmount += selected - ordinary; }
        if (selected < ordinary) { down++; downwardAmount += ordinary - selected; }
        if (trace) diagnostics.add(Map.of("turn",view.getTurnNumber(),"hard",ordinary,"proposed",dynamic,
            "cap",cap,"selected",selected,"cash",self.getCash(),"stock",self.getStockTokens(),
            "offered24",observation.getCandidates().stream().anyMatch(q -> q.getCommand().equals("buy-tokens 24"))));
        return "buy-tokens " + selected;
    }

    private static int parse(String command) {
        if (!command.startsWith("buy-tokens ")) throw new IllegalStateException("Expected token purchase");
        return Integer.parseInt(command.substring("buy-tokens ".length()));
    }

    void receipt(Map<String,Object> fields) {
        fields.put("arm",arm);
        fields.put("bidMetrics",Map.of("decisions",bids,"eligibleCap",capWindows,"increases",up,
            "decreases",down,"upwardTokens",upwardAmount,"downwardTokens",downwardAmount));
        if (trace) fields.put("bidTrace", diagnostics);
    }
}
