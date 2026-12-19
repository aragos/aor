import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.CardEffectData;
import dev.aragos.aor.CardEffectSpec;
import dev.aragos.aor.CardOfferView;
import dev.aragos.aor.ai.BotCandidate;

import java.util.Comparator;
import java.util.List;

/** Challenger policies see the acting player's observation and offers. All bids are sealed. */
enum HumanStrategy {
    HARD, CAPITAL, OPENING_ORDER, BLACK_DEATH, COMMODITY, LEADER;

    String choose(ReleasedHard.Decision work, String hard) {
        return switch (this) {
            case HARD -> hard;
            case CAPITAL -> capital(work, hard);
            case OPENING_ORDER -> openingOrder(work, hard);
            case BLACK_DEATH -> plague(work, hard);
            case COMMODITY -> commodity(work, hard);
            case LEADER -> leader(work, hard);
        };
    }

    private static List<BotCandidate> choices(ReleasedHard.Decision work) {
        return work.observation().getCandidates();
    }

    private static boolean offered(ReleasedHard.Decision work, String command) {
        return choices(work).stream().anyMatch(c -> c.getCommand().equals(command));
    }

    private static double value(BotCandidate c, String key) {
        return c.getFeatures().getOrDefault(key, 0.0);
    }

    private static String capital(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("bid-capital ") && !hard.startsWith("choose-capital ")) return hard;
        var cards = work.view().getHand().stream()
                .map(c -> CardEffectData.INSTANCE.forCard(c.getDefinition().getId()))
                .filter(CardEffectSpec.CommodityChoices.class::isInstance)
                .map(CardEffectSpec.CommodityChoices.class::cast).toList();
        var targets = work.view().getCatalog().getProvinces().stream()
                .filter(p -> p.getCapital() != null && cards.stream().anyMatch(card ->
                        card.getChoices().stream().anyMatch(p.getCommodities()::contains)))
                .map(p -> "choose-capital " + p.getCapital()).toList();
        // A matching opening card makes first choice worth paying $1 over the observed $3.
        if (hard.startsWith("bid-capital ")) return targets.isEmpty() ? "bid-capital 0" : "bid-capital 4";
        return targets.contains(hard) ? hard : targets.stream().filter(t -> offered(work, t)).findFirst().orElse(hard);
    }

    private static String openingOrder(ReleasedHard.Decision work, String hard) {
        if (!hard.startsWith("buy-tokens ") || !Integer.valueOf(1).equals(work.view().getTurnNumber())) return hard;
        var forecast = work.view().getExpansionForecast();
        if (forecast == null || forecast.getPeacefulMarkets().isEmpty()) return hard;
        int budget = Integer.parseInt(hard.substring("buy-tokens ".length()));
        // Move just ahead of the largest observed cluster we can cross while funding two markets.
        int need = forecast.getPeacefulMarkets().stream().mapToInt(p -> p.getRequiredTokens()).sorted().limit(2).sum();
        for (int cluster : List.of(36, 17, 9)) {
            String command = "buy-tokens " + (cluster - 1);
            if (budget >= cluster && need < cluster && offered(work, command)) return command;
        }
        return hard;
    }

    private static String plague(ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("play-cards")) return hard;
        var areas = choices(work).stream().filter(c -> value(c, "card.black-death") > 0).toList();
        if (areas.isEmpty() || (!hard.equals("pass") && areas.stream().noneMatch(c -> hard.equals(c.getCommand()))))
            return hard;
        var best = areas.stream().max(Comparator.comparingDouble(HumanStrategy::netLoss)
                .thenComparing(c -> c.getCommand().equals(hard))).orElseThrow();
        if (netLoss(best) > 0) return best.getCommand();
        return offered(work, "pass") ? "pass" : hard;
    }

    private static double netLoss(BotCandidate c) {
        // Own losses benefit all three rivals; an average opponent loss benefits this seat.
        return value(c, "planning.areaOwnLoss") + value(c, "planning.areaOpponentLoss") / 3;
    }

    private static String commodity(ReleasedHard.Decision work, String hard) {
        if (work.view().getEndingTriggered()) return hard;
        if (hard.startsWith("place ") || hard.startsWith("attack ")) {
            var options = choices(work).stream().filter(c -> c.getCommand().startsWith("place ")
                    && value(c, "planning.marketMarkerIncome") > 0).toList();
            var best = options.stream().max(Comparator.comparingDouble(HumanStrategy::marketReturn));
            var ordinary = choices(work).stream().filter(c -> hard.equals(c.getCommand())).findFirst();
            if (best.isPresent() && ordinary.isPresent() && marketReturn(best.get()) > marketReturn(ordinary.get()) + 5)
                return best.get().getCommand();
        }
        if (hard.startsWith("play ") && offered(work, "pass")) {
            var choice = choices(work).stream().filter(c -> hard.equals(c.getCommand())).findFirst().orElseThrow();
            if (value(choice, "planning.reachableRetention") < -5) return "pass";
        }
        return hard;
    }

    private static double marketReturn(BotCandidate c) {
        return value(c, "planning.heldCommodity") + 0.4 * value(c, "planning.publicCommodity")
                + value(c, "planning.marketMarkerIncome") - c.getTokenCost();
    }

    private static String leader(ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("play-cards")) return hard;
        var leaders = work.view().getCardOffers().stream()
                .filter(c -> c.getPlayable() && !c.getLeaderDiscounts().isEmpty()).toList();
        boolean playingLeader = leaders.stream().anyMatch(c -> hard.split(" ").length > 1
                && c.getReference().equals(hard.split(" ")[1]));
        if (leaders.isEmpty() || (!playingLeader && !hard.equals("pass"))) return hard;
        var best = leaders.stream().filter(c -> offered(work, "play " + c.getReference()))
                .max(Comparator.comparingInt(c -> usableCredit(work, c)));
        if (best.isPresent() && usableCredit(work, best.get()) > 0) return "play " + best.get().getReference();
        return offered(work, "pass") ? "pass" : hard;
    }

    private static int usableCredit(ReleasedHard.Decision work, CardOfferView card) {
        var view = work.view();
        var rivals = view.getPlayers().stream().filter(p -> !p.getId().getValue().equals(work.observation().getPlayerId())
                && p.getAdvances().contains(AdvanceId.PATRONAGE)).toList();
        int cash = work.observation().getAvailableCash();
        int rebates = card.getLeaderDiscounts().stream().mapToInt(c -> c.getRebate()).sum();
        int benefit = 0;
        int exposure = 0;
        for (var credit : card.getLeaderDiscounts()) {
            var quote = view.getAdvanceOffers().stream().filter(q -> q.getAdvance() == credit.getAdvance()
                    && (q.getUnavailableReason() == null || q.getUnavailableReason().equals("INSUFFICIENT_CASH")))
                    .findFirst();
            if (quote.isPresent() && quote.get().getPrice() != null
                    && quote.get().getPrice() - credit.getEffectiveDiscount() <= cash + rebates)
                benefit = Math.max(benefit, Math.min(quote.get().getPrice(), credit.getEffectiveDiscount()));
            if (!view.getEffects().getLeaders().isEmpty()
                    && rivals.stream().anyMatch(r -> !r.getAdvances().contains(credit.getAdvance())))
                exposure = Math.max(exposure, credit.getConditionalAmount());
        }
        return benefit + rebates - exposure;
    }
}
