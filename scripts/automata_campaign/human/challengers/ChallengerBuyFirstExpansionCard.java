import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Take a cheap expansion card before passing with unused tokens. */
public final class ChallengerBuyFirstExpansionCard implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.equals("pass") || work.view().getCurrentEpoch() == 3
                || !Integer.valueOf(3).equals(work.view().getExpansionCardCost())) return hard;
        return work.observation().getCandidates().stream().map(BotCandidate::getCommand)
                .filter("buy-expansion-card"::equals).findFirst().orElse(hard);
    }
}
