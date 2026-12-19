import dev.aragos.aor.ai.BotCandidate;
import java.util.Comparator;

/** Stop overpaying for turn position when the stock cannot supply extra tokens. */
public final class ChallengerLateTokenEconomy implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("buy-tokens ") || work.view().getCurrentEpoch() != 3) return hard;
        int bid = Integer.parseInt(hard.substring(11));
        var quotes = work.view().getTokenPurchaseOffers();
        var original = quotes.stream().filter(q -> q.getAmount() == bid).findFirst().orElseThrow();
        return quotes.stream().filter(q -> q.getAmount() >= 0 && q.getAmount() < bid
                        && q.getPoolAfter() == original.getPoolAfter())
                .mapToInt(q -> q.getAmount()).min().stream().mapToObj(q -> "buy-tokens " + q)
                .findFirst().orElse(hard);
    }
}
