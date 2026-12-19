import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Complete economical markets to leave tokens for a second expansion. */
public final class ChallengerCheapMarketChain implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("place ") || work.view().getCurrentEpoch() == 3) return hard;
        var choices = work.observation().getCandidates();
        var ordinary = choices.stream().filter(c -> c.getCommand().equals(hard)).findFirst().orElseThrow();
        java.util.function.ToDoubleFunction<BotCandidate> score = c ->
                c.getFeatures().getOrDefault("planning.marketMarkerIncome", 0.0) + 0.25 * c.getFeatures().getOrDefault("planning.heldCommodity", 0.0) - 2 * c.getTokenCost();
        return choices.stream().filter(c -> c.getCommand().startsWith("place ") && c.getFeatures().getOrDefault("planning.marketMarkerIncome", 0.0) > 0)
                .filter(c -> score.applyAsDouble(c) > score.applyAsDouble(ordinary) + 2)
                .max(Comparator.comparingDouble(score)).map(BotCandidate::getCommand).orElse(hard);
    }
}
