import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Keep the starting treasury and take the last choice of capital. */
public final class ChallengerCapitalSaveTreasury implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        return hard.startsWith("bid-capital ") ? "bid-capital 0" : hard;
    }
}
