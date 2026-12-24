import dev.aragos.aor.Stage;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/** Observe every seat on the fixed reference deals, leaving each Hard decision unchanged. */
public final class CardAudit implements CampaignArena.Controller {
    private int blackDeathPlays;
    private int selfHits;
    private int avoidable;
    private int ordinaryLeaders;
    private int unfunded;
    private int exposed;
    private int protectedLeaders;

    @Override
    public String choose(int seat, ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("play-cards")) return hard;
        String family = StrategyOptions.cardFamily(work, hard);
        if ("black-death".equals(family)) {
            var features = StrategyOptions.cards(family, work, hard).getFirst().features();
            blackDeathPlays++;
            if (features.get("ownMarkers") > 0 || features.get("ownTokens") > 0) selfHits++;
            if (features.get("avoidableSelfHarm") > 0) avoidable++;
        } else if ("leader".equals(family) && work.view().getStage() == Stage.PLAY_CARDS) {
            var features = StrategyOptions.cards(family, work, hard).getFirst().features();
            ordinaryLeaders++;
            if (features.get("unfundedCredit") > 0) unfunded++;
            if (features.get("exposed") > 0) exposed++;
            if (features.get("protection") > 0) protectedLeaders++;
        }
        return hard;
    }

    private void report(int count) throws Exception {
        var arena = new CampaignArena(count, Path.of("web/public/assets/automata"));
        for (int seed = 92017; seed <= 92024; seed++) {
            var request = CampaignArena.JSON.valueToTree(Map.of(
                "count", count, "seat", 0, "seed", seed, "adopters", List.of(),
                "map", "standard", "drawThree", false, "deckModification", false,
                "initialCard", "any", "immediateMasterArtDiscard", false));
            arena.play(request, this);
        }
        System.out.printf("%dp deaths %d hits %d avoidable %d leaders %d unfunded %d "
                + "exposed %d paid %d%n", count, blackDeathPlays, selfHits, avoidable,
            ordinaryLeaders, unfunded, exposed, protectedLeaders);
    }

    public static void main(String[] args) throws Exception {
        for (int count = 3; count <= 6; count++) {
            new CardAudit().report(count);
        }
    }
}
