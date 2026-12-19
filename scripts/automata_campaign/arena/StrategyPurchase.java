import dev.aragos.aor.AdvanceCategory;
import dev.aragos.aor.AdvanceData;
import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.AdvanceQuote;
import dev.aragos.aor.Commodity;
import dev.aragos.aor.Epoch;
import dev.aragos.aor.EventId;
import dev.aragos.aor.GameView;
import dev.aragos.aor.HolyIndulgence;
import dev.aragos.aor.MiseryRules;
import dev.aragos.aor.MiseryStep;
import dev.aragos.aor.PieceSide;
import dev.aragos.aor.PlayerEconomy;
import dev.aragos.aor.PlayerView;
import dev.aragos.aor.ai.BotCandidate;
import java.util.Arrays;
import java.util.Collections;
import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.IntStream;

/** Offline purchase forecasts from the actor's quotes, public discards and current holdings. */
final class StrategyPurchase {
    enum Focus {
        ORDINARY, LATE, DANGER, ECONOMY;

        boolean accepts(ReleasedHard.Decision work) {
            return switch (this) {
                case ORDINARY -> true;
                case DANGER -> danger(work);
                case LATE -> work.view().getTurnNumber() >= 9 || work.view().getEndingTriggered()
                    || work.view().getCurrentEpoch() == Epoch.THREE.getNumber()
                    && work.view().getDeckRemaining() <= 2 * active(work.view());
                case ECONOMY -> work.observation().getCandidates().stream()
                    .anyMatch(c -> economic(c) && safe(work.view(), c.getCommand()));
            };
        }

        private static boolean economic(BotCandidate candidate) {
            if (!candidate.getFamily().equals("advance")) return false;
            var f = candidate.getFeatures();
            return candidate.getCommand().equals("buy-advance " + AdvanceId.HOLY_INDULGENCE.getLetter())
                || f.getOrDefault("reach", 0.) > 0
                || f.getOrDefault("income", 0.) + f.getOrDefault("planning.advanceIncomeCorrection", 0.)
                    + f.getOrDefault("planning.foregoneInterest", 0.) != 0;
        }
    }

    private static long active(GameView view) {
        return view.getPlayers().stream().filter(p -> p.getMisery() != MiseryStep.CHAOS).count();
    }

    private static PlayerView actor(ReleasedHard.Decision work) {
        String id = work.observation().getPlayerId();
        return work.view().getPlayers().stream().filter(p -> p.getId().getValue().equals(id))
            .findFirst().orElseThrow(() -> new IllegalArgumentException("Missing purchase actor " + id));
    }

    /** One full Commerce shock can add five spaces. Consider debt before optional relief. */
    static boolean danger(ReleasedHard.Decision work) {
        var self = actor(work);
        long reserve = work.view().getStabilizationCost();
        var after = self.getCash() < reserve
            ? MiseryRules.INSTANCE.payDebt(self.getMisery(), reserve) : self.getMisery();
        return headroom(after) <= 5;
    }

    private static int headroom(MiseryStep step) {
        return MiseryStep.CHAOS.ordinal() - step.ordinal();
    }

    private static AdvanceQuote quote(GameView view, String command) {
        var id = AdvanceId.Companion.fromLetter(command.charAt(command.length() - 1));
        return view.getAdvanceOffers().stream().filter(o -> o.getAdvance() == id)
            .findFirst().orElseThrow(() -> new IllegalArgumentException("Missing quote for " + command))
            .getPriceBreakdown();
    }

    /** Keep the incumbent on ties. Never override it with an immediately fatal advance. */
    static boolean safe(GameView view, String command) {
        return !command.startsWith("buy-advance ")
            || quote(view, command).getMiseryAfter() != MiseryStep.CHAOS;
    }

    static List<PurchaseOptions.Option> guarded(ReleasedHard.Decision work, String incumbent) {
        return PurchaseOptions.options(work, incumbent).stream()
            .filter(option -> option.command().equals(incumbent) || safe(work.view(), option.command()))
            .toList();
    }

    static List<PurchaseOptions.Option> options(ReleasedHard.Decision work, String incumbent,
                                                Set<String> publicDiscards) {
        var forecast = new StrategyPurchase(work, publicDiscards);
        return guarded(work, incumbent).stream().map(forecast::project).toList();
    }

    private final GameView view;
    private final PlayerView self;
    private final Set<String> discarded;
    private final int rivals;
    private final int owners;
    private final int grain;
    private final double drawRounds;

    private StrategyPurchase(ReleasedHard.Decision work, Set<String> publicDiscards) {
        view = work.view();
        self = actor(work);
        discarded = publicDiscards;
        var others = view.getPlayers().stream().filter(p -> !p.getId().equals(self.getId())
            && p.getMisery() != MiseryStep.CHAOS).toList();
        rivals = others.size();
        owners = (int) others.stream()
            .filter(p -> p.getAdvances().contains(AdvanceId.HOLY_INDULGENCE)).count();
        var markets = view.getBoard().stream().filter(p -> p.getMarker() != null
            && p.getMarker().getOwner().equals(self.getId())
            && p.getMarker().getSide() == PieceSide.COLOURED).map(p -> p.getId()).collect(Collectors.toSet());
        grain = (int) view.getCatalog().getProvinces().stream().filter(p -> markets.contains(p.getId())
            && p.getCommodities().contains(Commodity.GRAIN)).count();
        // Static proxy for future rounds, ignoring recycled cards and discretionary extra draws.
        int introductions = Arrays.stream(Epoch.values()).filter(e -> e.getNumber() > view.getCurrentEpoch())
            .mapToInt(e -> view.getRules().cardsForEpoch(e).size()).sum();
        drawRounds = view.getEndingTriggered() ? 0 : (view.getDeckRemaining() + introductions)
            / (rivals + 1.0);
    }

    /** Project stopping after this offer, paying stabilization in cash whenever possible. */
    private PurchaseOptions.Option project(PurchaseOptions.Option option) {
        var owned = EnumSet.noneOf(AdvanceId.class);
        owned.addAll(self.getAdvances());
        int cash = self.getCash();
        int rating = view.getReliefRatingAvailable();
        var misery = self.getMisery();
        boolean indulgence = false;
        if (!option.command().equals("pass")) {
            var quote = quote(view, option.command());
            var acquired = quote.getAdvance();
            owned.add(acquired);
            indulgence = acquired == AdvanceId.HOLY_INDULGENCE;
            rating += AdvanceData.INSTANCE.definition(acquired).getMiseryRelief();
            cash -= quote.getPrice();
            misery = quote.getMiseryAfter();
        }

        long reserve = PlayerEconomy.INSTANCE.stabilizationCost(self.getHandCount(),
            owned.contains(AdvanceId.MIDDLE_CLASS));
        var stabilized = cash < reserve ? MiseryRules.INSTANCE.payDebt(misery, reserve) : misery;
        if (cash >= reserve) cash -= Math.toIntExact(reserve);
        int[] counts = new int[AdvanceCategory.values().length];
        for (var advance : owned) counts[AdvanceData.INSTANCE.definition(advance).getCategory().ordinal()]++;
        int tiers = Arrays.stream(counts).min().orElseThrow();
        var recovery = recover(stabilized, tiers, cash, rating, owned.contains(AdvanceId.ENLIGHTENMENT));
        var opening = opening(self.getPoolTokens(), self.getStockTokens(), owners, rivals,
            owned.contains(AdvanceId.HOLY_INDULGENCE));
        var expanded = MiseryRules.INSTANCE.payDebt(recovery.after(),
            Math.max(0, -opening.cashChange() - recovery.cashLeft()));
        var income = owned.contains(AdvanceId.NEW_WORLD) ? MiseryRules.INSTANCE.shift(expanded, -1) : expanded;

        var features = new LinkedHashMap<>(option.features());
        features.put("survival.stabilizationSteps", (double) (stabilized.ordinal() - misery.ordinal()));
        features.put("survival.tiers", (double) tiers);
        features.put("survival.relief", (double) (stabilized.ordinal() - recovery.after().ordinal()));
        features.put("survival.headroom", (double) headroom(income));
        features.put("survival.forcedChaos", stabilized == MiseryStep.CHAOS ? 1.0 : 0.0);
        boolean lastAdvance = owned.size() == AdvanceId.values().length;
        events(features, counts, owned.contains(AdvanceId.IMPROVED_AGRICULTURE), headroom(income),
            lastAdvance || view.getEndingTriggered());
        economy(features, opening, indulgence, lastAdvance);
        return new PurchaseOptions.Option(option.command(), Collections.unmodifiableMap(features),
            option.heuristic());
    }

    record Recovery(MiseryStep after, int cashLeft) {}

    /** As in PlayerEconomy.reliefQuote, halve and round up each space before spending this turn's MR. */
    static Recovery recover(MiseryStep step, int tiers, int cash, int rating, boolean enlightened) {
        if (step == MiseryStep.CHAOS) return new Recovery(step, cash);
        for (int i = 0; i < tiers && step != MiseryStep.ZERO; i++) {
            var next = MiseryRules.INSTANCE.shift(step, -1);
            int cost = step.getValue() - next.getValue();
            if (enlightened) cost = (cost + 1) / 2;
            int credit = Math.min(rating, cost);
            if (cost - credit > cash) break;
            rating -= credit;
            cash -= cost - credit;
            step = next;
        }
        return new Recovery(step, cash);
    }

    record Opening(int tokenChange, int cashChange) {}

    /** Hold rival ownership fixed until Expansion. Shortfalls settle in cash before misery. */
    static Opening opening(int pool, int stock, int owners, int rivals, boolean ownsIndulgence) {
        int required = HolyIndulgence.TOKENS_PER_RIVAL * (ownsIndulgence ? rivals - owners : -owners);
        int tokens = Math.clamp(required, -pool, stock);
        return new Opening(tokens, required - tokens);
    }

    private void economy(Map<String, Double> f, Opening opening, boolean indulgence, boolean lastAdvance) {
        double rounds = lastAdvance ? 0 : drawRounds;
        double swing = indulgence ? HolyIndulgence.TOKENS_PER_RIVAL * rivals : 0;
        f.put("economy.indulgenceSwing", swing);
        f.put("economy.indulgenceFuture", swing * rounds);
        f.put("economy.tokenChange", (double) opening.tokenChange());
        f.put("economy.cashChange", (double) opening.cashChange());
        f.put("economy.ownerShare", f.getOrDefault("rivals", 0.) / Math.max(1, rivals));
        f.put("economy.futureIncome", f.getOrDefault("income", 0.) * rounds);
        // A single new affordable market kept through the projected rounds, holding rivals still.
        double market = f.getOrDefault("fundedRoutes", 0.) > 0 ? view.getPlayers().size() : 0;
        f.put("economy.marketIncome", market * (1 + rounds));
    }

    /** Public exposure to four global shocks if played next. Hidden locations are never inspected. */
    private void events(Map<String, Double> f, int[] counts, boolean agriculture, int room, boolean lastTurn) {
        int famine = shock(EventId.FAMINE, Math.max(0, 4 - grain - (agriculture ? 1 : 0)));
        int mysticism = shock(EventId.MYSTICISM_ABOUNDS, 4 - counts[AdvanceCategory.SCIENCE.ordinal()]);
        int revolt = shock(EventId.REVOLUTIONARY_UPRISINGS, counts[AdvanceCategory.COMMERCE.ordinal()]);
        int strife = shock(EventId.RELIGIOUS_STRIFE, counts[AdvanceCategory.RELIGION.ordinal()]);
        int total = famine + mysticism + revolt + strife;
        long fatal = room == 0 ? 0 : IntStream.of(famine, mysticism, revolt, strife)
            .filter(steps -> steps >= room).count();
        f.put("survival.eventSpaces", (double) total);
        f.put("survival.fatalEvents", (double) fatal);
        f.put("survival.finalExposure", lastTurn ? (double) Math.max(0, total - room + 1) : 0);
    }

    private int shock(EventId event, int spaces) {
        if (event == EventId.RELIGIOUS_STRIFE && view.getCurrentEpoch() < Epoch.TWO.getNumber()) return 0;
        return discarded.contains(event.getCardId()) ? 0 : spaces;
    }
}
