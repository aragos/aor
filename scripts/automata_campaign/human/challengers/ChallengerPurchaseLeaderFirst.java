import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Play a usable leader before losing exclusive access. */
public final class ChallengerPurchaseLeaderFirst implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.equals("pass") || !work.view().getEffects().getLeaders().isEmpty()) return hard;
        return HumanStrategy.LEADER.choose(work, hard);
    }
}
