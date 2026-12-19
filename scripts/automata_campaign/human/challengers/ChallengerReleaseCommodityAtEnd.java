import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Collect a favorable commodity payout once the end has been triggered. */
public final class ChallengerReleaseCommodityAtEnd implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.equals("pass") || !work.view().getEndingTriggered()) return hard;
        return ResearchPair.choose(CampaignArena.JSON.createObjectNode()
                .put("family", "commodity-pay-now").put("threshold", 1), work, hard);
    }
}
