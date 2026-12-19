import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.PlayerEconomy;
import dev.aragos.aor.ai.BotCandidate;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.Map;

/** Exercise the pilot projections against real decisions and refreshed offers after purchases. */
public final class PurchaseOptionsTest implements CampaignArena.Controller {
    private int pendingSeat;
    private PurchaseOptions.Option pending;
    private int followupChecks;
    private int fundedHeavens;
    private int unlocks;
    private int discounts;

    @Override
    public String choose(int seat, ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("purchase-advances")) {
            pending = null;
            return hard;
        }
        if (pending != null && seat == pendingSeat) checkFollowups(work);
        var options = PurchaseOptions.options(work, hard);
        if (PurchaseOptions.hasChoice(work, hard) != (options.size() > 1)) {
            throw new AssertionError("Eligibility differed from actual choice count");
        }
        checkOffers(work, hard, options);
        for (var option : options) {
            var features = option.features();
            if (!Double.isFinite(option.heuristic())
                    || !features.values().stream().allMatch(Double::isFinite)) {
                throw new AssertionError("Non-finite purchase feature");
            }
            if (option.command().equals("buy-advance A") && features.get("fundedRoutes") > 0) {
                fundedHeavens++;
            }
        }
        var best = options.stream().max(Comparator.comparingDouble(PurchaseOptions.Option::heuristic))
            .orElseThrow();
        pending = best.command().startsWith("buy-advance ") ? best : null;
        pendingSeat = seat;
        return best.command();
    }

    private static void checkOffers(ReleasedHard.Decision work, String hard,
                                    List<PurchaseOptions.Option> options) {
        var expected = work.observation().getCandidates().stream().map(BotCandidate::getCommand)
            .filter(c -> hard.startsWith("patronize ") ? hard.equals(c)
                : c.equals("pass") || c.startsWith("buy-advance "))
            .sorted(Comparator.comparing((String c) -> !c.equals(hard)).thenComparing(c -> c))
            .toList();
        if (!options.stream().map(PurchaseOptions.Option::command).toList().equals(expected)) {
            throw new AssertionError("Purchase slate did not match command offers");
        }
    }

    private void checkFollowups(ReleasedHard.Decision work) {
        int cash = work.observation().getAvailableCash();
        var view = work.view();
        long count = view.getAdvanceOffers().stream().filter(o -> o.getUnavailableReason() == null)
            .filter(o -> cash - o.getPrice() >= (o.getAdvance() == AdvanceId.MIDDLE_CLASS
                ? PlayerEconomy.INSTANCE.stabilizationCost(view.getHand().size(), true)
                : view.getStabilizationCost())).count();
        if (pending.features().get("followups") != count) {
            throw new AssertionError("Predicted follow-ups differ from refreshed offers after "
                + pending + ", actual count " + count);
        }
        if (pending.features().get("unlocked") > 0) unlocks++;
        if (pending.features().get("savings") > 0) discounts++;
        followupChecks++;
    }

    public static void main(String[] args) throws Exception {
        var arena = new CampaignArena(4, Path.of("web/public/assets/automata"));
        var test = new PurchaseOptionsTest();
        for (int i = 0; i < 8; i++) {
            var request = CampaignArena.JSON.valueToTree(Map.of(
                "seed", 92017 + i, "count", 4, "seat", i % 4, "adopters", List.of(),
                "map", i % 2 == 0 ? "standard" : "european", "drawThree", i % 4 >= 2,
                "deckModification", i >= 4, "immediateMasterArtDiscard", i % 3 == 0,
                "initialCard", i % 4 == 0 ? "commodity-only" : "any", "trace", true));
            arena.play(request, test);
        }
        if (test.fundedHeavens == 0 || test.unlocks == 0 || test.discounts == 0) {
            throw new AssertionError("Expected funded Heavens crossings, unlocks and savings");
        }
        System.out.println("Verified " + test.followupChecks + " purchase forecasts including "
            + test.unlocks + " unlocks and " + test.discounts + " repricings across eight games");
    }
}
