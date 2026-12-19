import dev.aragos.aor.PlayerId;

/** Act immediately before a rival whose last two public token purchases were identical. */
public final class ChallengerRivalBidHistory implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("buy-tokens ")) return hard;
        var history = work.view().getPastTokenPurchases();
        if (history.size() < 2) return hard;
        var last = history.getLast();
        var earlier = history.get(history.size() - 2);
        var self = new PlayerId(work.observation().getPlayerId());
        int ordinary = Integer.parseInt(hard.substring(11));
        return last.entrySet().stream()
                .filter(e -> !self.equals(e.getKey()) && e.getValue().equals(earlier.get(e.getKey())))
                .mapToInt(e -> e.getValue() - 1)
                .filter(bid -> bid >= 1 && bid < ordinary && ordinary - bid <= 3)
                .filter(bid -> work.view().getTokenPurchaseOffers().stream().anyMatch(q -> q.getAmount() == bid))
                .max().stream().mapToObj(bid -> "buy-tokens " + bid).findFirst().orElse(hard);
    }
}
