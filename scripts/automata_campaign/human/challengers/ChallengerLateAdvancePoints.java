import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Spend late advances on the largest net final score. */
public final class ChallengerLateAdvancePoints implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("buy-advance ") || work.view().getCurrentEpoch() != 3) return hard;
        var choices = work.observation().getCandidates();
        var ordinary = choices.stream().filter(c -> c.getCommand().equals(hard)).findFirst().orElseThrow();
        java.util.function.ToDoubleFunction<BotCandidate> score = c ->
                c.getFeatures().getOrDefault("planning.finalAdvanceScore", 0.0);
        return choices.stream().filter(c -> c.getCommand().startsWith("buy-advance "))
                .filter(c -> score.applyAsDouble(c) > score.applyAsDouble(ordinary) + 5)
                .max(Comparator.comparingDouble(score)).map(BotCandidate::getCommand).orElse(hard);
    }
}
