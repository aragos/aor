import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.AdvanceOfferView;
import dev.aragos.aor.CardOfferView;
import dev.aragos.aor.LeaderDiscountView;
import dev.aragos.aor.LeaderRules;
import dev.aragos.aor.MiseryStep;
import dev.aragos.aor.PlayerEconomy;
import dev.aragos.aor.PlayerView;
import dev.aragos.aor.Stage;
import dev.aragos.aor.ViolationCode;
import dev.aragos.aor.ai.BotCandidate;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

/** Compare playing, protecting or holding using the acting seat's current offers. */
final class StrategyLeaders {
    static List<PurchaseOptions.Option> options(ReleasedHard.Decision work, List<BotCandidate> candidates) {
        var forecast = new StrategyLeaders(work);
        return candidates.stream().map(forecast::project).toList();
    }

    private final PlayerView self;
    private final Map<String, CardOfferView> offers;
    private final Map<AdvanceId, AdvanceOfferView> advances;
    private final List<PlayerView> patrons;
    private final boolean last;
    private final long reserve;
    private final long saved;
    private final double remaining;

    private StrategyLeaders(ReleasedHard.Decision work) {
        var view = work.view();
        var actor = work.observation().getPlayerId();
        self = view.getPlayers().stream().filter(p -> p.getId().getValue().equals(actor))
            .findFirst().orElseThrow(() -> new IllegalArgumentException("Missing leader actor " + actor));
        offers = view.getCardOffers().stream().collect(Collectors.toMap(
            o -> "card." + o.getReference(), Function.identity()));
        advances = view.getAdvanceOffers().stream().collect(Collectors.toMap(
            AdvanceOfferView::getAdvance, Function.identity()));
        patrons = view.getPlayers().stream().filter(p -> !p.getId().equals(self.getId())
            && p.getMisery() != MiseryStep.CHAOS && p.getAdvances().contains(AdvanceId.PATRONAGE)).toList();
        last = view.getStage() == Stage.FINAL_CARD_PLAY;
        reserve = last ? 0 : PlayerEconomy.INSTANCE.stabilizationCost(self.getHandCount() - 1,
            self.getAdvances().contains(AdvanceId.MIDDLE_CLASS));
        saved = last ? 0 : view.getStabilizationCost() - reserve;
        remaining = 1.0 - work.observation().getContext().getOrDefault("endgame", 0.);
    }

    private PurchaseOptions.Option project(BotCandidate candidate) {
        String command = candidate.getCommand();
        if (command.equals("pass")) return new PurchaseOptions.Option(command, Map.of("play", 0.), 0);
        var offer = offers.get(candidate.getGroup());
        var credits = offer.getLeaderDiscounts();
        int protection = candidate.getCashCost();
        int rebate = credits.stream().mapToInt(LeaderDiscountView::getRebate).sum();
        long cash = (long) self.getCash() + rebate - protection;
        var f = new LinkedHashMap<String, Double>();
        f.put("play", 1.);
        // Escrow in Final Card Play has no remaining Patronage window.
        f.put("finalProtection", last ? (double) protection : 0.);
        f.put("protection", (double) protection);
        f.put("rebate", (double) rebate);
        f.put("reserveSaved", (double) saved);
        f.put("reserveGapChange", (double) (Math.max(0, reserve - cash)
            - Math.max(0, reserve + saved - self.getCash())));
        if (!last) {
            purchases(f, credits, cash, rebate);
            exposure(f, offer, protection);
        }
        return new PurchaseOptions.Option(command, Collections.unmodifiableMap(f), 0);
    }

    /**
     * Largest single usable saving in dollars. Quotes already include earlier leaders. Consider
     * the next purchase before shipping, further card receipts or changes in prerequisites.
     * Unfunded credit flags a timing question, even when later play could make it usable.
     */
    private void purchases(Map<String, Double> f, List<LeaderDiscountView> credits, long cash, int rebate) {
        int nominal = 0, affordable = 0, reserved = 0, unlocked = 0;
        for (var credit : credits) {
            var offer = advances.get(credit.getAdvance());
            if (offer == null) continue;
            nominal = Math.max(nominal, credit.getEffectiveDiscount());
            String reason = offer.getUnavailableReason();
            if (reason != null && !reason.equals(ViolationCode.INSUFFICIENT_CASH.name())) continue;
            var quote = offer.getPriceBreakdown();
            if (quote == null || quote.getMiseryAfter() == MiseryStep.CHAOS) continue;
            int saving = Math.min(credit.getEffectiveDiscount(), quote.getPrice());
            int price = quote.getPrice() - saving;
            if (price > cash || saving == 0) continue;
            affordable = Math.max(affordable, saving);
            if (price <= cash - reserve) reserved = Math.max(reserved, saving);
            if (quote.getPrice() > cash) unlocked++;
        }
        f.put("affordableSaving", (double) affordable);
        f.put("reservedSaving", (double) reserved);
        f.put("unlocked", (double) unlocked);
        f.put("retainedCredit", remaining * nominal);
        f.put("unfundedCredit", nominal > 0 && rebate == 0 && affordable == 0 ? 1. : 0.);
    }

    /**
     * Public exposure to existing Patronage owners. The largest nominal unowned credit per
     * rival is an incentive proxy. A claimant pays once and might later use multiple credits.
     * No future claim, purchase or protection receipt is assumed.
     */
    private void exposure(Map<String, Double> f, CardOfferView offer, int protection) {
        boolean exposed = offer.getProtectionMax() != null;
        int potential = 0, net = 0, interested = 0;
        for (var rival : patrons) {
            var held = rival.getAdvances();
            int bonus = LeaderRules.INSTANCE.writtenRecordBonus(held);
            int credit = offer.getLeaderDiscounts().stream().filter(c -> !held.contains(c.getAdvance()))
                .mapToInt(c -> c.getConditionalAmount() + bonus).max().orElse(0);
            potential += credit;
            if (exposed && rival.getCash() >= protection && credit > protection) {
                interested++;
                net += credit - protection;
            }
        }
        f.put("exposed", exposed ? 1. : 0.);
        f.put("displayShield", exposed ? 0. : potential);
        f.put("patronCredit", (double) net);
        f.put("interestedPatrons", (double) interested);
    }
}
