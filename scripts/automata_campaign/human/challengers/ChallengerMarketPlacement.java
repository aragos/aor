import java.util.Comparator;
import dev.aragos.aor.ai.BotCandidate;

/** Compare market returns only when Hard already intends a peaceful placement. */
public final class ChallengerMarketPlacement implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision decision, String baseline) {
        if (!baseline.startsWith("place ") || decision.view().getEndingTriggered()) return baseline;
        var candidates = decision.observation().getCandidates();
        var ordinary = candidates.stream().filter(c -> baseline.equals(c.getCommand()))
                .findFirst().orElseThrow();
        return candidates.stream().filter(c -> c.getCommand().startsWith("place "))
                .filter(c -> c.getFeatures().getOrDefault("planning.marketMarkerIncome", 0.0) > 0)
                .filter(c -> income(c) > income(ordinary) + 5)
                .max(Comparator.comparingDouble(ChallengerMarketPlacement::income))
                .map(BotCandidate::getCommand).orElse(baseline);
    }

    private static double income(BotCandidate candidate) {
        var features = candidate.getFeatures();
        return features.getOrDefault("planning.heldCommodity", 0.0)
                + 0.4 * features.getOrDefault("planning.publicCommodity", 0.0)
                + features.getOrDefault("planning.marketMarkerIncome", 0.0) - candidate.getTokenCost();
    }
}
