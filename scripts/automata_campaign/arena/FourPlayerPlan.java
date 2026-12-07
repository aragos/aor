import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.CardEffectData;
import dev.aragos.aor.CardEffectSpec;
import dev.aragos.aor.CardRules;
import dev.aragos.aor.Commodity;
import dev.aragos.aor.ExpansionAction;
import dev.aragos.aor.ExpansionOfferView;
import dev.aragos.aor.GameView;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.PlayerView;
import dev.aragos.aor.ProvinceDefinition;
import dev.aragos.aor.ProvinceId;
import dev.aragos.aor.TokenPurchaseOfferView;
import dev.aragos.aor.ai.BotObservation;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Seat-local, research-only controller. One instance follows one focal seat for one game. */
final class FourPlayerPlan {
    /** Distances are tokens, reserves and benefits are dollars, probabilities are fractions. */
    private record Settings(int distance, int cashReserve, int focusCount, double margin,
                            double minValuePerToken, double minAttackChance) {
        static Settings named(String name) {
            return switch (name) {
                case "guarded" -> new Settings(4, 16, 1, 2.75, 3.5, 0.65);
                case "balanced" -> new Settings(8, 12, 2, 1.5, 2.5, 0.52);
                case "bold" -> new Settings(14, 8, 3, 0.75, 1.8, 0.42);
                default -> throw new IllegalArgumentException("Unknown market plan: " + name);
            };
        }
    }

    private record Target(ProvinceId id, int tokens, boolean overseas, boolean contested,
                          double expectedValue) {
        double valuePerToken() { return expectedValue / tokens; }
    }

    private record Portfolio(List<Target> markets, int uncommitted, double expectedValue) {}
    private record Funding(TokenPurchaseOfferView quote, Portfolio portfolio, double utility) {}

    private final Settings settings;
    private final boolean bids;
    private final boolean follow;
    private final Map<String, Integer> counts = new LinkedHashMap<>();
    private Integer planTurn;
    private List<Target> intent = List.of();
    private List<Target> alternatives = List.of();
    private final Set<ProvinceId> attempted = new HashSet<>();
    private final Set<ProvinceId> realized = new HashSet<>();
    private int actionsRemaining;

    FourPlayerPlan(String configuration, boolean bids, boolean follow) {
        settings = Settings.named(configuration);
        this.bids = bids;
        this.follow = follow;
    }

    List<String> plannedDestinations() {
        return intent.stream().map(target -> target.id().getValue()).toList();
    }

    Map<String, Integer> metrics() { return Map.copyOf(counts); }

    private void count(String key) { counts.merge(key, 1, Integer::sum); }

    String choose(GameView view, BotObservation observation, String hardCommand) {
        var actor = new PlayerId(observation.getPlayerId());
        if (!attempted.isEmpty() && realized.size() < attempted.size()) {
            for (var province : view.getBoard()) {
                if (attempted.contains(province.getId()) && province.getMarker() != null
                        && province.getMarker().getOwner().equals(actor) && realized.add(province.getId())) {
                    count("attemptedMarketsObservedOwned");
                }
            }
        }
        return switch (observation.getDecision()) {
            case "buy-tokens" -> considerFunding(view, observation, actor, hardCommand);
            case "expand" -> followPlan(view, observation, actor, hardCommand);
            default -> hardCommand;
        };
    }

    private String considerFunding(GameView view, BotObservation observation, PlayerId actor,
                                   String hardCommand) {
        planTurn = view.getTurnNumber();
        intent = List.of();
        alternatives = List.of();
        actionsRemaining = 0;
        attempted.clear();
        realized.clear();
        var forecast = view.getExpansionForecast();
        if (forecast == null || !hardCommand.startsWith("buy-tokens ")) return hardCommand;
        var quotes = view.getTokenPurchaseOffers();
        int normalAmount = Integer.parseInt(hardCommand.substring("buy-tokens ".length()));
        var normal = quotes.stream().filter(q -> q.getAmount() == normalAmount).findFirst().orElse(null);
        if (normal == null) return hardCommand;
        var self = self(view, actor);
        if (self.getStockMarkers() == 0) return hardCommand;

        var market = new MarketValues(view, self);
        var choices = new ArrayList<Target>();
        for (var p : forecast.getPeacefulMarkets()) {
            choices.add(market.target(p.getDestination(), p.getRequiredTokens(), p.getUsesOverseasSlot(), false, 1));
        }
        for (var p : forecast.getContestedMarkets()) {
            // Initiative has not been revealed yet. Actual dice odds are checked during Expansion.
            choices.add(market.target(p.getDestination(), p.getRequiredTokens(), p.getUsesOverseasSlot(), true, 0.60));
        }
        choices.removeIf(p -> p.valuePerToken() < settings.minValuePerToken());
        choices.sort(Comparator.comparingDouble(Target::valuePerToken).reversed()
                .thenComparing(p -> p.id().getValue()));
        if (choices.isEmpty()) return hardCommand;

        int slots = forecast.getOverseasSlots();
        var baseline = funding(normal, normal, choices, self.getStockMarkers(), slots, view, actor);
        var best = baseline;
        int reserve = Math.min(normal.getCashAfter(),
                settings.cashReserve() + (int) Math.min(30L, view.getStabilizationCost()));
        var commands = new HashSet<String>();
        observation.getCandidates().forEach(candidate -> commands.add(candidate.getCommand()));
        for (var quote : quotes) {
            if (quote.getAmount() < 0 || Math.abs(quote.getAmount() - normalAmount) > settings.distance()
                    || quote.getCashAfter() < reserve || !commands.contains("buy-tokens " + quote.getAmount())) continue;
            var trial = funding(quote, normal, choices, self.getStockMarkers(), slots, view, actor);
            if (trial.utility() > best.utility()) best = trial;
        }
        if (best.utility() - baseline.utility() < settings.margin()) best = baseline;
        if (best.portfolio().markets().isEmpty()) return hardCommand;
        intent = best.portfolio().markets().stream().limit(settings.focusCount()).toList();
        alternatives = choices.stream().filter(t -> !intent.contains(t)).limit(3).toList();
        actionsRemaining = intent.size();
        count("turnsWithMarketPlan");
        int delta = Integer.compare(best.quote().getAmount(), normalAmount);
        if (delta != 0) count(delta > 0 ? "higherBidProposals" : "lowerBidProposals");
        return bids ? "buy-tokens " + best.quote().getAmount() : hardCommand;
    }

    private Funding funding(TokenPurchaseOfferView quote, TokenPurchaseOfferView normal,
                            List<Target> choices, int markers, int slots, GameView view, PlayerId actor) {
        int remaining = quote.getPoolAfter();
        double gain = 0;
        var selected = new ArrayList<Target>();
        for (var t : choices) {
            if (markers == 0) break;
            if (t.tokens() > remaining || (t.overseas() && slots == 0)) continue;
            selected.add(t);
            remaining -= t.tokens();
            if (t.overseas()) slots--;
            markers--;
            // Later targets are less likely to remain available after rivals expand.
            gain += t.expectedValue() / (1.0 + 0.45 * (selected.size() - 1));
        }
        double laterRivals = 0;
        var history = view.getPastTokenPurchases();
        if (!history.isEmpty()) {
            for (var entry : history.getLast().entrySet()) {
                if (entry.getKey().equals(actor)) continue;
                laterRivals += Integer.compare(quote.getAmount(), entry.getValue()) * 0.5;
            }
        }
        // Give ordinary Hard spending an opportunity cost even when its exact targets are unseen.
        double utility = gain - quote.getCost() - 0.55 * Math.abs(quote.getAmount() - normal.getAmount())
                + 0.5 * Math.min(6, remaining) - 1.2 * laterRivals;
        return new Funding(quote, new Portfolio(selected, remaining, gain), utility);
    }

    private String followPlan(GameView view, BotObservation observation, PlayerId actor, String hardCommand) {
        if (actionsRemaining == 0 || !java.util.Objects.equals(planTurn, view.getTurnNumber())) return hardCommand;
        var authorized = new HashSet<String>();
        observation.getCandidates().forEach(c -> authorized.add(c.getCommand()));
        var live = new HashMap<ProvinceId, ExpansionOfferView>();
        view.getExpansionOffers().forEach(o -> live.put(o.getDestination(), o));
        var values = new MarketValues(view, self(view, actor));
        var target = available(intent, live, authorized, values);
        boolean substitute = target == null;
        if (substitute) target = available(alternatives, live, authorized, values);
        if (target == null) {
            count("planAbandoned");
            actionsRemaining = 0;
            return hardCommand;
        }
        String proposal = order(live.get(target.id()));
        String chosen = follow ? proposal : hardCommand;
        if (!proposal.equals(hardCommand)) count("expansionDisagreements");
        if (substitute) count("substituteProposals");
        // Control and bid-only arms receive credit for the same action if Hard selects it unaided.
        if (chosen.equals(proposal)) {
            attempted.add(target.id());
            actionsRemaining--;
            count(target.contested() ? "plannedAttackSubmitted" : "plannedPlacementSubmitted");
            if (substitute) count("substituteSubmitted");
        }
        return chosen;
    }

    private Target available(List<Target> targets, Map<ProvinceId, ExpansionOfferView> live,
                             Set<String> authorized, MarketValues values) {
        for (var target : targets) {
            var offer = live.get(target.id());
            if (attempted.contains(target.id()) || offer == null || !offer.getBlockers().isEmpty()
                    || offer.getRequiredTokens() < 1 || offer.getPrimaryAction() == ExpansionAction.INSPECT
                    || target.contested() != (offer.getPrimaryAction() == ExpansionAction.ATTACK)) continue;
            double chance = target.contested() ? java.util.Objects.requireNonNull(offer.getCompetitionWinProbability()) : 1;
            if (chance < settings.minAttackChance() || !authorized.contains(order(offer))) continue;
            var current = values.target(target.id(), offer.getRequiredTokens(), target.overseas(), target.contested(), chance);
            if (current.valuePerToken() >= settings.minValuePerToken()) return current;
        }
        return null;
    }

    private static String order(ExpansionOfferView offer) {
        return offer.getPrimaryAction() == ExpansionAction.ATTACK ? "attack " + offer.getDestination()
                : "place " + offer.getRequiredTokens() + " " + offer.getDestination();
    }

    private static PlayerView self(GameView view, PlayerId actor) {
        return view.getPlayers().stream().filter(p -> p.getId().equals(actor)).findFirst().orElseThrow();
    }

    /** Current market receipts, public supply and own hand. A contested gain is only a forecast. */
    private static final class MarketValues {
        final GameView view;
        final PlayerView self;
        final Map<ProvinceId, ProvinceDefinition> provinces = new HashMap<>();
        final Map<ProvinceId, PlayerId> owners = new HashMap<>();
        final Map<Commodity, Integer> bases = new EnumMap<>(Commodity.class);
        final Map<Commodity, Integer> offsets = new EnumMap<>(Commodity.class);
        final Map<Commodity, Integer> outside = new EnumMap<>(Commodity.class);
        final Map<Commodity, Integer> holdings = new EnumMap<>(Commodity.class);
        final Map<ProvinceId, Double> threatenedReceipts = new HashMap<>();
        final List<Set<Commodity>> hand = new ArrayList<>();

        MarketValues(GameView view, PlayerView self) {
            this.view = view;
            this.self = self;
            view.getCatalog().getProvinces().forEach(p -> provinces.put(p.getId(), p));
            view.getCatalog().getCommodities().forEach(c -> bases.put(c.getId(), c.getBaseValue()));
            view.getCommodityCards().forEach(c -> outside.put(c.getCommodity(), c.getUnplayed()));
            for (var card : view.getHand()) {
                if (CardEffectData.INSTANCE.forCard(card.getDefinition().getId()) instanceof CardEffectSpec.CommodityChoices c) {
                    hand.add(c.getChoices());
                    c.getChoices().forEach(g -> outside.computeIfPresent(g, (key, n) -> n - 1));
                }
            }
            for (var row : view.getCommodityPayouts()) {
                var commodity = row.getCommodity();
                int offset = row.getAdjustments().isEmpty() ? 0 : row.getAdjustments().getFirst().getPayoutOffset();
                offsets.put(commodity, offset);
                for (var owner : row.getOwners()) {
                    if (owner.getPlayer().equals(self.getId())) {
                        holdings.put(commodity, owner.getMarketCount());
                    } else {
                        int lower = CardRules.INSTANCE.commodityPayoutBox(owner.getMarketCount() - 1, owner.getIndustryBonus() > 0, offset);
                        int loss = owner.getPayout() - bases.get(commodity) * lower * lower;
                        for (var province : owner.getProvinces()) {
                            owners.put(province, owner.getPlayer());
                            threatenedReceipts.merge(province, loss * 0.18 * Math.min(2, outside.getOrDefault(commodity, 0)), Double::sum);
                        }
                    }
                }
            }
        }

        int payout(Commodity commodity, int extra) {
            int box = CardRules.INSTANCE.commodityPayoutBox(holdings.getOrDefault(commodity, 0) + extra,
                    self.getAdvances().contains(AdvanceId.INDUSTRY), offsets.getOrDefault(commodity, 0));
            return bases.get(commodity) * box * box;
        }

        Target target(ProvinceId id, int tokens, boolean overseas, boolean contested, double chance) {
            var goods = provinces.get(id).getCommodities();
            double incomeTurns = view.getEndingTriggered() ? 1.0 : view.getCurrentEpoch() == 3 ? 1.5 : 2.4;
            double value = view.getPlayers().size() * incomeTurns;
            for (var commodity : goods) {
                value += 0.2 * Math.min(2, outside.getOrDefault(commodity, 0))
                        * (payout(commodity, 1) - payout(commodity, 0));
            }
            for (var card : hand) {
                int before = 0, after = 0;
                for (var commodity : card) {
                    before = Math.max(before, payout(commodity, 0));
                    after = Math.max(after, payout(commodity, goods.contains(commodity) ? 1 : 0));
                }
                value += 0.55 * (after - before);
            }
            var owner = owners.get(id);
            if (contested && owner != null) {
                value += threatenedReceipts.getOrDefault(id, 0.0);
                boolean exposed = view.getCathedralPairs().stream().anyMatch(pair -> pair.getOwner().equals(owner)
                        && pair.getOpponent().equals(self.getId()) && !pair.getUsed());
                if (exposed) chance *= 0.30;
            }
            return new Target(id, tokens, overseas, contested, chance * value);
        }
    }
}
