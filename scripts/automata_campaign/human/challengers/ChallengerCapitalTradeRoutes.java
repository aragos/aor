import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Choose a capital with connections to near-term commodity markets. */
public final class ChallengerCapitalTradeRoutes implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("choose-capital ")) return hard;
        var choices = work.observation().getCandidates();
        var ordinary = choices.stream().filter(c -> c.getCommand().equals(hard)).findFirst().orElseThrow();
        java.util.function.ToDoubleFunction<BotCandidate> score = c ->
                c.getFeatures().getOrDefault("capitalCommodityPotential", 0.0) + c.getFeatures().getOrDefault("reach", 0.0);
        return choices.stream().filter(c -> c.getCommand().startsWith("choose-capital "))
                .filter(c -> score.applyAsDouble(c) > score.applyAsDouble(ordinary) + 0)
                .max(Comparator.comparingDouble(score)).map(BotCandidate::getCommand).orElse(hard);
    }
}
