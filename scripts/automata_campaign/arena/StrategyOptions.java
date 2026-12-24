import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.AdvanceCredit;
import dev.aragos.aor.AdvanceData;
import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.AdvancePurchases;
import dev.aragos.aor.AdvanceQuote;
import dev.aragos.aor.CardChoiceKind;
import dev.aragos.aor.CardChoiceView;
import dev.aragos.aor.EventId;
import dev.aragos.aor.GameView;
import dev.aragos.aor.PlannedAction;
import dev.aragos.aor.PlayerEconomy;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.PlayerView;
import dev.aragos.aor.Stage;
import dev.aragos.aor.ai.BotCandidate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

/** Offline controls and phase-specific projections from the deciding seat's observation only. */
final class StrategyOptions {
    static PurchasePlanner.Choice purchase(String arm, ReleasedHard.Decision work, String hard,
            Function<List<PlannedAction>, ActivityPlanPreview> preview, PurchasePilot.Model model) {
        var mode = switch (arm) {
            case "short" -> PurchasePlanner.Search.TWO_PURCHASES;
            case "locked" -> PurchasePlanner.Search.ROOT_OFFERS_ONLY;
            case "basket" -> PurchasePlanner.Search.FULL;
            default -> throw new IllegalArgumentException("Unknown purchase control " + arm);
        };
        var tree = PurchasePlanner.project(work, hard, preview, mode);
        if (arm.equals("basket")) tree = baskets(tree, work.observation().getAvailableCash(),
            work.view().getHand().size());
        return PurchasePlanner.choose(tree, model);
    }

    /** Compare each prefix to stopping once, dropping unrealized follow-up opportunities. */
    static PurchasePlanner.Tree baskets(PurchasePlanner.Tree tree, int cash, int hand) {
        var result = new ArrayList<PurchasePlanner.Node>();
        for (var node : tree.nodes()) {
            var option = node.option();
            if (option.command().equals("pass")) {
                result.add(node);
                continue;
            }
            String command = option.command();
            var values = new LinkedHashMap<String, Double>();
            if (node.parent() >= 0) {
                var parent = result.get(node.parent()).option();
                command = parent.command();
                values.putAll(parent.features());
            }
            option.features().forEach((key, value) -> {
                switch (key) {
                    case "followups", "unlocked", "savings", "cashShare", "handExposure" -> {}
                    case "reserveGap" -> values.put(key, value);
                    case "reliefTier", "routeValue" -> values.merge(key, value, Math::max);
                    default -> values.merge(key, value, Double::sum);
                }
            });
            double share = values.get("cashCost") / Math.max(1.0, cash);
            values.put("cashShare", share);
            values.put("handExposure", share * hand);
            var basket = new PurchaseOptions.Option(command, Collections.unmodifiableMap(values), 0);
            result.add(new PurchasePlanner.Node(-1, basket, 0));
        }
        return new PurchasePlanner.Tree(tree.hard(), List.copyOf(result));
    }

    // Only a pass can be shared by the card evaluators. A hand reference is local to this
    // decision, so classify by its definition rather than the spelling of the play command.
    static final List<String> CARDS = List.of("commodity", "black-death", "leader");

    static String cardFamily(ReleasedHard.Decision work, String command) {
        if (!command.startsWith("play ")) return null;
        var reference = command.split(" ", 3)[1];
        var definition = work.view().getHand().stream()
            .filter(card -> card.getReference().equals(reference))
            .findFirst().orElseThrow().getDefinition();
        return switch (definition.getKind()) {
            case LEADER -> "leader";
            case EVENT -> definition.getId().equals(EventId.BLACK_DEATH.getCardId())
                ? "black-death" : null;
            case COMMODITY -> command.contains(" commodity ") ? "commodity" : null;
        };
    }

    static List<PurchaseOptions.Option> cards(String family, ReleasedHard.Decision work, String hard) {
        if (!work.observation().getDecision().equals("play-cards")
                || !(hard.equals("pass") || family.equals(cardFamily(work, hard)))) return List.of();
        // Bare play and explicit zero protection resolve identically. Keep Hard's exact
        // spelling for its own play and prefer bare play for the remaining leaders.
        var unique = new LinkedHashMap<String, BotCandidate>();
        work.observation().getCandidates().stream()
            .filter(c -> c.getCommand().equals("pass") || family.equals(cardFamily(work, c.getCommand())))
            .sorted(Comparator.comparing((BotCandidate c) -> !hard.equals(c.getCommand()))
                .thenComparing(BotCandidate::getCommand))
            .forEach(c -> {
                var command = c.getCommand();
                var key = command.endsWith(" protect 0")
                    ? command.substring(0, command.length() - " protect 0".length()) : command;
                unique.putIfAbsent(key, c);
            });
        var candidates = List.copyOf(unique.values());
        if (candidates.isEmpty() || !candidates.getFirst().getCommand().equals(hard))
            throw new IllegalArgumentException("The card decision requires the selected offer.");
        if (candidates.size() == 1 && hard.equals("pass")) return List.of();
        return switch (family) {
            case "black-death" -> StrategyEvents.options(work, candidates);
            case "leader" -> StrategyLeaders.options(work, candidates);
            case "commodity" -> new StrategyOptions(work).commodities(candidates);
            default -> throw new IllegalArgumentException("Unknown card family " + family);
        };
    }

    private static boolean accepts(String family, String command) {
        return switch (family) {
            case "bid" -> command.startsWith("buy-tokens ");
            case "expansion" -> command.equals("pass") || command.startsWith("place ")
                || command.startsWith("attack ") || command.equals("buy-expansion-card");
            case "names", "purchase" -> command.equals("pass") || command.startsWith("buy-advance ");
            default -> throw new IllegalArgumentException("Unknown strategy family " + family);
        };
    }

    static boolean eligible(String family, ReleasedHard.Decision work, String hard) {
        if (CARDS.contains(family)) return cards(family, work, hard).size() > 1;
        var decision = switch (family) {
            case "bid" -> "buy-tokens";
            case "expansion" -> "expand";
            case "names", "purchase" -> "purchase-advances";
            default -> throw new IllegalArgumentException("Unknown strategy family " + family);
        };
        return work.observation().getDecision().equals(decision) && accepts(family, hard)
            && work.observation().getCandidates().stream()
                .anyMatch(c -> !hard.equals(c.getCommand()) && accepts(family, c.getCommand())
                    && StrategyPurchase.safe(work.view(), c.getCommand()));
    }

    /** The baseline can include a routed reply or an override made earlier in this controller. */
    static List<PurchaseOptions.Option> options(String family, ReleasedHard.Decision work,
                                               String hard, Set<String> publicDiscards) {
        if (CARDS.contains(family)) {
            var slate = cards(family, work, hard);
            return slate.isEmpty() ? List.of(new PurchaseOptions.Option(hard, Map.of(), 0)) : slate;
        }
        if (!eligible(family, work, hard)) return List.of(new PurchaseOptions.Option(hard, Map.of(), 0));
        if (family.equals("purchase")) return StrategyPurchase.options(work, hard, publicDiscards);
        var candidates = work.observation().getCandidates().stream()
            .filter(c -> accepts(family, c.getCommand()))
            .sorted(Comparator.comparing((BotCandidate c) -> !hard.equals(c.getCommand()))
                .thenComparing(BotCandidate::getCommand)).toList();
        if (!hard.equals(candidates.getFirst().getCommand())) {
            throw new IllegalArgumentException("Selected action missing from this seat's offers " + hard);
        }
        if (family.equals("names")) {
            return candidates.stream()
                .filter(c -> c.getCommand().equals(hard) || StrategyPurchase.safe(work.view(), c.getCommand()))
                .map(c -> new PurchaseOptions.Option(c.getCommand(),
                Map.of("name." + c.getCommand().substring(c.getCommand().lastIndexOf(' ') + 1), 1.0),
                0)).toList();
        }
        var projection = new StrategyOptions(work);
        return switch (family) {
            case "bid" -> projection.bids(candidates);
            case "expansion" -> projection.expansions(candidates, work);
            default -> throw new IllegalArgumentException("Unknown strategy family " + family);
        };
    }

    private final GameView view;
    private final PlayerView self;
    private final double late;
    private final long reserve;

    private StrategyOptions(ReleasedHard.Decision work) {
        view = work.view();
        var actor = new PlayerId(work.observation().getPlayerId());
        self = view.getPlayers().stream().filter(p -> p.getId().equals(actor)).findFirst().orElseThrow();
        late = work.observation().getContext().getOrDefault("endgame", 0.0);
        reserve = stabilization(self.getHandCount());
    }

    private long stabilization(int hand) {
        return PlayerEconomy.INSTANCE.stabilizationCost(hand, self.getAdvances().contains(AdvanceId.MIDDLE_CLASS));
    }

    /** At these pre-Purchase decisions all held category credits are from previous turns.
     * Without a published quote, use the standing price before any new leader discounts. */
    private List<Integer> purchasePrices() {
        var prices = new ArrayList<Integer>();
        var held = self.getAdvances();
        for (var id : AdvanceId.values()) {
            var definition = AdvanceData.INSTANCE.definition(id);
            if (held.contains(id) || !held.containsAll(definition.getPrerequisites())
                    || definition.getCategory() == view.getEffects().getPapalCategory()) continue;
            var offer = view.getAdvanceOffers().stream().filter(o -> o.getAdvance() == id).findFirst();
            if (offer.isPresent()) {
                prices.add(offer.get().getPriceBreakdown().getPrice());
                continue;
            }
            var credits = held.stream().map(a -> AdvanceData.INSTANCE.definition(a))
                .filter(a -> a.getCategory() == definition.getCategory() && a.getCredit() > 0)
                .map(a -> new AdvanceCredit(a.getId(), a.getCredit())).toList();
            int research = AdvancePurchases.INSTANCE.institutionalResearchCredit(id,
                held.contains(AdvanceId.INSTITUTIONAL_RESEARCH));
            prices.add(new AdvanceQuote(id, definition.getCost(), credits, research, List.of(),
                self.getMisery(), self.getMisery()).getPrice());
        }
        return prices;
    }

    private static double affordable(List<Integer> prices, long cash) {
        return prices.stream().filter(p -> p <= cash).count();
    }

    private static PurchaseOptions.Option option(BotCandidate candidate, Map<String, Double> features) {
        return new PurchaseOptions.Option(candidate.getCommand(), Collections.unmodifiableMap(features), 0);
    }

    private static double plan(BotCandidate candidate, String key) {
        return candidate.getFeatures().get("planning.tokenValue.v2.plan." + key);
    }

    private List<PurchaseOptions.Option> bids(List<BotCandidate> candidates) {
        var offers = view.getTokenPurchaseOffers().stream().collect(Collectors.toMap(
            q -> "buy-tokens " + q.getAmount(), Function.identity()));
        var prices = purchasePrices();
        double before = affordable(prices, self.getCash() - reserve);
        var prior = view.getPastTokenPurchases().stream().flatMap(turn -> turn.entrySet().stream())
            .filter(bid -> !bid.getKey().equals(self.getId())).map(Map.Entry::getValue).toList();
        // Restore the economic scales in BotTokenPlanProjection for a one-token difference.
        var portfolios = new HashMap<Integer, Double>();
        for (var c : candidates) {
            portfolios.put(offers.get(c.getCommand()).getPoolAfter(), 100 * plan(c, "heldCommodity")
                + 30 * plan(c, "publicCommodity") + 320 * plan(c, "income"));
        }
        return candidates.stream().map(c -> {
            var quote = offers.get(c.getCommand());
            double amount = quote.getAmount();
            double cost = quote.getCost();
            int pool = quote.getPoolAfter();
            double value = portfolios.get(pool);
            double earlier = prior.stream().mapToDouble(bid -> amount < bid ? 1 : amount == bid ? 0.5 : 0)
                .average().orElse(0);
            var f = new LinkedHashMap<String, Double>();
            f.put("amount", amount);
            f.put("cost", cost);
            f.put("received", (double) quote.getTokensReceived());
            f.put("cashShare", cost / Math.max(1, self.getCash()));
            f.put("reserveGap", (double) Math.max(0, reserve - quote.getCashAfter()));
            f.put("lostPurchases", before - affordable(prices, quote.getCashAfter() - reserve));
            f.put("earlier", earlier);
            f.put("lateOrder", earlier * late);
            f.put("lateSpend", cost * late);
            f.put("peaceful", 10 * c.getFeatures().get("planning.tokenValue.v1.affordablePeaceful"));
            f.put("contested", 10 * c.getFeatures().get("planning.tokenValue.v1.affordableContested"));
            f.put("marginalValue", value - portfolios.getOrDefault(pool - 1, value));
            f.put("heldCommodity", 100 * plan(c, "heldCommodity"));
            f.put("publicCommodity", 200 * plan(c, "publicCommodity"));
            f.put("income", 100 * plan(c, "income"));
            f.put("lateIncome", late * f.get("income"));
            f.put("interest", 100 * plan(c, "interest"));
            f.put("unused", 32 * plan(c, "uncommittedTokens"));
            return option(c, f);
        }).toList();
    }

    private List<PurchaseOptions.Option> expansions(List<BotCandidate> candidates,
                                                   ReleasedHard.Decision work) {
        var planning = work.observation().getExpansionPlanning();
        var steps = planning.getSteps();
        var markets = candidates.stream().filter(c -> {
            var step = steps.get(c.getCommand());
            return step != null && step.getMarkerCost() > 0;
        }).toList();
        return candidates.stream().map(c -> {
            var command = c.getCommand();
            var step = steps.get(command);
            boolean attack = command.startsWith("attack ");
            boolean stop = command.equals("pass");
            int marker = step == null ? 0 : step.getMarkerCost();
            int overseas = step == null ? 0 : step.getNewOverseasCost();
            int after = stop ? 0 : self.getPoolTokens() - c.getTokenCost();
            // Hold routes fixed. A second market must still fit alongside this commitment.
            long viable = markets.stream().filter(other -> {
                var next = steps.get(other.getCommand());
                return other.getTokenCost() <= after && !c.getGroup().equals(other.getGroup())
                    && marker + next.getMarkerCost() <= planning.getMarkerStock()
                    && overseas + next.getNewOverseasCost() <= planning.getOverseasSlots();
            }).count();
            var features = c.getFeatures();
            double risk = features.getOrDefault("risk", 0.0);
            double chance = 1 - risk / Math.max(1, c.getTokenCost());
            var f = new LinkedHashMap<String, Double>();
            f.put("pass", stop ? 1.0 : 0.0);
            f.put("card", command.equals("buy-expansion-card") ? 1.0 : 0.0);
            f.put("attack", attack ? 1.0 : 0.0);
            f.put("tokens", (double) c.getTokenCost());
            f.put("tokenShare", c.getTokenCost() / Math.max(1.0, self.getPoolTokens()));
            f.put("risk", risk);
            f.put("market", chance * marker);
            f.put("overseas", (double) overseas);
            f.put("preservesMarket", viable > 0 ? 1.0 : 0.0);
            f.put("viableMarkets", (double) viable);
            f.put("stranded", viable == 0 ? (double) (stop ? self.getPoolTokens() : after) : 0.0);
            f.put("income", features.getOrDefault("income", 0.0));
            f.put("lateIncome", f.get("income") * late);
            f.put("lateRisk", risk * late);
            f.put("progress", features.getOrDefault("progress", 0.0));
            f.put("commodity", features.getOrDefault("commodity", 0.0));
            f.put("heldCommodity", features.getOrDefault("planning.heldCommodity", 0.0));
            f.put("publicCommodity", features.getOrDefault("planning.publicCommodity", 0.0));
            f.put("deniedCommodity", features.getOrDefault("planning.commodityDenial", 0.0));
            return option(c, f);
        }).toList();
    }

    private List<PurchaseOptions.Option> commodities(List<BotCandidate> candidates) {
        var choices = view.getCardOffers().stream().flatMap(o -> o.getChoices().stream())
            .filter(c -> c.getKind() == CardChoiceKind.COMMODITY && c.getCommand() != null)
            .collect(Collectors.toMap(CardChoiceView::getCommand, Function.identity()));
        var rivals = view.getScores().stream().filter(s -> s.getTotal() != null
            && !s.getPlayer().equals(self.getId())).toList();
        int highest = rivals.stream().mapToInt(s -> s.getTotal()).max().orElse(0);
        var leaders = rivals.stream().filter(s -> s.getTotal() == highest).map(s -> s.getPlayer())
            .collect(Collectors.toSet());
        boolean last = view.getStage() == Stage.FINAL_CARD_PLAY;
        var prices = last ? List.<Integer>of() : purchasePrices();
        long saved = last ? 0 : reserve - stabilization(self.getHandCount() - 1);
        double before = affordable(prices, self.getCash() - reserve);
        return candidates.stream().map(c -> {
            if (c.getCommand().equals("pass")) return option(c, Map.of("sell", 0.0));
            var choice = choices.get(c.getCommand());
            double own = 0, others = 0, maximum = 0, leader = 0;
            for (var change : choice.getCashChanges()) {
                double payout = change.getAfter() - change.getBefore();
                if (change.getPlayer().equals(self.getId())) own += payout;
                else {
                    others += payout;
                    maximum = Math.max(maximum, payout);
                    if (leaders.contains(change.getPlayer())) leader = Math.max(leader, payout);
                }
            }
            var f = new LinkedHashMap<String, Double>();
            f.put("sell", 1.0);
            f.put("payout", own);
            f.put("rivalPayout", others);
            f.put("maxRival", maximum);
            f.put("leaderPayout", leader);
            f.put("lateMargin", late * (own - maximum));
            f.put("finalMargin", last ? own - leader : 0.0);
            f.put("growthForegone", -c.getFeatures().getOrDefault("planning.reachableRetention", 0.0));
            f.put("futureMatch", -c.getFeatures().getOrDefault("planning.reachableCommodityOption", 0.0));
            f.put("reserveSaved", (double) saved);
            f.put("reserveRecovered", last ? 0 : Math.min(own + saved, Math.max(0, reserve - self.getCash())));
            f.put("fundedPurchases", affordable(prices, self.getCash() + (long) own + saved - reserve) - before);
            return option(c, f);
        }).toList();
    }
}
