import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Hold a commodity only while a matching peaceful expansion is in reach. */
public final class ChallengerHoldForMatchingMarket implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        return hard.startsWith("play ") ? HumanStrategy.COMMODITY.choose(work, hard) : hard;
    }
}
