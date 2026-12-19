import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Redirect a plague only when the original target hits an owned market. */
public final class ChallengerPlagueAvoidOwnMarkets implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.contains(" area ")) return hard;
        var actual = work.observation().getCandidates().stream().filter(c -> c.getCommand().equals(hard))
                .findFirst().orElseThrow();
        if (actual.getFeatures().getOrDefault("planning.areaOwnLoss", 0.0) >= 0) return hard;
        return HumanStrategy.BLACK_DEATH.choose(work, hard);
    }
}
