import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Contest the market that cuts the most rival commodity income. */
public final class ChallengerDenyRivalCommodity implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("attack ")) return hard;
        var choices = work.observation().getCandidates();
        var ordinary = choices.stream().filter(c -> c.getCommand().equals(hard)).findFirst().orElseThrow();
        java.util.function.ToDoubleFunction<BotCandidate> score = c ->
                c.getFeatures().getOrDefault("planning.commodityDenial", 0.0) - 3 * c.getFeatures().getOrDefault("risk", 0.0) - c.getTokenCost();
        return choices.stream().filter(c -> c.getCommand().startsWith("attack "))
                .filter(c -> score.applyAsDouble(c) > score.applyAsDouble(ordinary) + 5)
                .max(Comparator.comparingDouble(score)).map(BotCandidate::getCommand).orElse(hard);
    }
}
