import java.util.Comparator;

/** On passing purchases, spend an expiring leader discount if the quoted advance preserves stabilization. */
public final class ChallengerUseLeaderCredit implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.equals("pass") || !work.observation().getDecision().equals("purchase-advances")) return hard;
        int cash = work.observation().getAvailableCash();
        return work.view().getAdvanceOffers().stream()
                .filter(q -> q.getUnavailableReason() == null && q.getPrice() != null && !q.getLeaderDiscounts().isEmpty())
                .filter(q -> cash - q.getPrice() >= work.view().getStabilizationCost())
                .sorted(Comparator.comparingInt(q -> q.getPrice()))
                .map(q -> "buy-advance " + q.getAdvance().getLetter())
                .filter(cmd -> work.observation().getCandidates().stream().anyMatch(c -> cmd.equals(c.getCommand())))
                .findFirst().orElse(hard);
    }
}
