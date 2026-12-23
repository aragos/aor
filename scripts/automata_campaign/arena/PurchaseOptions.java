import dev.aragos.aor.AdvanceData;
import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.AdvancePurchases;
import dev.aragos.aor.AdvanceQuote;
import dev.aragos.aor.AppliedLeaderDiscount;
import dev.aragos.aor.BoardPlacementRules;
import dev.aragos.aor.BoardPlayerProfile;
import dev.aragos.aor.BoardRulesContext;
import dev.aragos.aor.BoardState;
import dev.aragos.aor.CatalogConfiguration;
import dev.aragos.aor.CatalogVersion;
import dev.aragos.aor.ExpansionReach;
import dev.aragos.aor.GameView;
import dev.aragos.aor.LeaderRules;
import dev.aragos.aor.MiseryStep;
import dev.aragos.aor.PlacementPlan;
import dev.aragos.aor.PlayerEconomy;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.PlayerView;
import dev.aragos.aor.ProvinceDefinition;
import dev.aragos.aor.ProvinceId;
import dev.aragos.aor.ProvincePieces;
import dev.aragos.aor.RuleViolation;
import dev.aragos.aor.ShippingCapability;
import dev.aragos.aor.TokenHolding;
import dev.aragos.aor.ViolationCode;
import dev.aragos.aor.ai.BotCandidate;
import java.util.Collections;
import java.util.Comparator;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import kotlinx.collections.immutable.ExtensionsKt;

/** One acting seat's public board, hand and price quotes for a single Purchase decision. */
final class PurchaseOptions {
    /** Dollar amounts, counts and interaction terms only. Command is metadata, never a feature. */
    record Option(String command, Map<String, Double> features, double heuristic) {}

    private final GameView view;
    private final PlayerView self;
    private final double remaining;
    private final double priority;
    private final List<ProvinceDefinition> closedMarkets;
    private final BoardRulesContext board;

    /** Cheap eligibility query for selecting a training position before projecting it. */
    static boolean hasChoice(ReleasedHard.Decision work, String hard) {
        return work.observation().getDecision().equals("purchase-advances")
            && !hard.startsWith("patronize ")
            && work.observation().getCandidates().stream()
                .anyMatch(c -> eligible(c) && !c.getCommand().equals(hard));
    }

    private static boolean eligible(BotCandidate candidate) {
        return candidate.getFamily().equals("advance") || candidate.getCommand().equals("pass");
    }

    /** Preserve the incumbent on ties. Patronage decisions stay entirely with the controller. */
    static List<Option> options(ReleasedHard.Decision work, String hard) {
        var observation = work.observation();
        if (!observation.getDecision().equals("purchase-advances")) {
            throw new IllegalArgumentException("Expected a purchase-advances decision");
        }
        if (hard.startsWith("patronize ")) return List.of(new Option(hard, Map.of(), 0));
        var candidates = observation.getCandidates().stream()
            .filter(PurchaseOptions::eligible)
            .sorted(Comparator.comparing((BotCandidate c) -> !c.getCommand().equals(hard))
                .thenComparing(BotCandidate::getCommand)).toList();
        if (candidates.isEmpty() || !candidates.getFirst().getCommand().equals(hard)) {
            throw new IllegalArgumentException("Hard selected an unavailable purchase: " + hard);
        }
        var projection = new PurchaseOptions(work, candidates);
        return candidates.stream().map(projection::option).toList();
    }

    private PurchaseOptions(ReleasedHard.Decision work, List<BotCandidate> candidates) {
        view = work.view();
        var actor = new PlayerId(work.observation().getPlayerId());
        self = view.getPlayers().stream().filter(p -> p.getId().equals(actor)).findFirst()
            .orElseThrow(() -> new IllegalArgumentException("Missing purchase actor"));
        remaining = 1.0 - work.observation().getContext().getOrDefault("endgame", 0.0);
        priority = 1.0 - view.getTurnOrder().indexOf(actor) / (view.getPlayers().size() - 1.0);
        if (self.getStockMarkers() > 0 && candidates.stream().anyMatch(PurchaseOptions::route)) {
            board = publicBoard(view);
            closedMarkets = board.getConfiguration().getProvinces().stream()
                .filter(p -> !p.isSatellite() && !board.getBoard().getPieces().containsKey(p.getId()))
                .filter(p -> !reachable(board, p)).toList();
        } else {
            board = null;
            closedMarkets = List.of();
        }
    }

    private static boolean route(BotCandidate candidate) {
        return candidate.getFeatures().getOrDefault("reach", 0.0) > 0;
    }

    private Option option(BotCandidate candidate) {
        String command = candidate.getCommand();
        var metrics = new LinkedHashMap<String, Double>();
        boolean pass = command.equals("pass");
        metrics.put("pass", pass ? 1.0 : 0.0);
        if (pass) return new Option(command, Collections.unmodifiableMap(metrics), 0);

        var advance = AdvanceId.Companion.fromLetter(command.charAt(command.length() - 1));
        var owned = EnumSet.of(advance);
        owned.addAll(self.getAdvances());
        var quote = view.getAdvanceOffers().stream().filter(o -> o.getAdvance() == advance)
            .findFirst().orElseThrow(() -> new IllegalStateException("Missing price for " + command))
            .getPriceBreakdown();
        int cashAfter = self.getCash() - quote.getPrice();
        double reserveGap = Math.max(0, stabilization(owned) - cashAfter);
        boolean chaos = quote.getMiseryAfter() == MiseryStep.CHAOS;
        double misery = chaos ? 0 : quote.getMiseryAfter().getValue() - self.getMisery().getValue();
        var next = chaos ? Followups.NONE : followups(owned, cashAfter);
        var access = !chaos && route(candidate) ? access(advance, owned) : Access.NONE;
        double price = quote.getPrice();
        var definition = AdvanceData.INSTANCE.definition(advance);
        double rivals = view.getPlayers().stream().filter(p -> !p.getId().equals(self.getId())
            && p.getMisery() != MiseryStep.CHAOS && p.getAdvances().contains(advance)).count();
        var existing = candidate.getFeatures();
        metrics.put("cashCost", price);
        metrics.put("discount", (double) quote.getEffectiveDiscount());
        double nonLeaderCredits = quote.getCategoryCredit() + quote.getInstitutionalResearchCredit();
        metrics.put("leaderCredit", Math.max(0, quote.getEffectiveDiscount() - nonLeaderCredits));
        metrics.put("futureCredit", definition.getCredit() * remaining);
        metrics.put("misery", misery);
        metrics.put("chaos", chaos ? 1.0 : 0.0);
        metrics.put("reliefRating", (double) definition.getMiseryRelief());
        metrics.put("reliefTier", existing.getOrDefault("planning.reliefTier", 0.0));
        metrics.put("income", existing.getOrDefault("income", 0.0)
            + existing.getOrDefault("planning.advanceIncomeCorrection", 0.0)
            + existing.getOrDefault("planning.foregoneInterest", 0.0));
        metrics.put("military", existing.getOrDefault("military", 0.0));
        metrics.put("rivals", rivals);
        metrics.put("lateSpend", price * (1.0 - remaining));
        metrics.put("cashShare", price / Math.max(1, self.getCash()));
        metrics.put("handExposure", self.getHandCount() * price / Math.max(1, self.getCash()));
        metrics.put("reserveGap", reserveGap);
        metrics.put("followups", (double) next.affordable);
        metrics.put("unlocked", (double) next.unlocked);
        metrics.put("savings", (double) next.savings);
        metrics.put("routes", (double) access.opened);
        metrics.put("fundedRoutes", (double) access.funded);
        metrics.put("earlyRoutes", priority * access.funded);
        metrics.put("routeValue", access.best);
        // Handwritten control values new opportunities and the ability to continue buying.
        // Breaking the stabilization reserve or immediate elimination favors stopping.
        double heuristic = chaos || reserveGap > 0 ? -1
            : next.unlocked + next.savings / 10.0 + 0.1 * next.affordable + access.funded;
        return new Option(command, Collections.unmodifiableMap(metrics), heuristic);
    }

    private long stabilization(Set<AdvanceId> owned) {
        return PlayerEconomy.INSTANCE.stabilizationCost(self.getHandCount(),
            owned.contains(AdvanceId.MIDDLE_CLASS));
    }

    private record Followups(int affordable, int unlocked, int savings) {
        static final Followups NONE = new Followups(0, 0, 0);
    }

    /** Reprice the next purchase only. Category credits stay frozen until the next turn. */
    private Followups followups(Set<AdvanceId> owned, int cashAfter) {
        int affordable = 0;
        int unlocked = 0;
        int savings = 0;
        for (var offer : view.getAdvanceOffers()) {
            var id = offer.getAdvance();
            if (owned.contains(id)) continue;
            var definition = AdvanceData.INSTANCE.definition(id);
            if (!owned.containsAll(definition.getPrerequisites())
                    || view.getEffects().getPapalCategory() == definition.getCategory()) continue;
            long reserve = id == AdvanceId.MIDDLE_CLASS
                ? PlayerEconomy.INSTANCE.stabilizationCost(self.getHandCount(), true)
                : stabilization(owned);
            var before = offer.getPriceBreakdown();
            int after = nextPrice(before, owned);
            if (cashAfter - after < reserve) continue;
            affordable++;
            if (!self.getAdvances().containsAll(definition.getPrerequisites())
                    || cashAfter - before.getPrice() < reserve) unlocked++;
            savings = Math.max(savings, before.getPrice() - after);
        }
        return new Followups(affordable, unlocked, savings);
    }

    private static int nextPrice(AdvanceQuote quote, Set<AdvanceId> owned) {
        int research = AdvancePurchases.INSTANCE.institutionalResearchCredit(
            quote.getAdvance(), owned.contains(AdvanceId.INSTITUTIONAL_RESEARCH));
        int bonus = LeaderRules.INSTANCE.writtenRecordBonus(owned);
        var leaders = quote.getLeaders();
        if (research == quote.getInstitutionalResearchCredit()
                && leaders.stream().allMatch(l -> l.getWrittenRecordBonus() == bonus)) {
            return quote.getPrice();
        }
        var updated = leaders.stream().map(l -> new AppliedLeaderDiscount(
            l.getLeaderCardId(), l.getBaseAmount(), bonus)).toList();
        return quote.copy(quote.getAdvance(), quote.getBaseCost(), quote.getAdvanceCredits(),
            research, updated, quote.getMiseryBefore(), quote.getMiseryAfter()).getPrice();
    }

    private record Access(int opened, int funded, double best) {
        static final Access NONE = new Access(0, 0, 0);
    }

    /**
     * Count empty markets newly reachable with one placement, holding other players fixed.
     * Funding is individual, based on the current pool before later phase adjustments.
     */
    private Access access(AdvanceId advance, Set<AdvanceId> owned) {
        if (closedMarkets.isEmpty()) return Access.NONE;
        var ships = switch (advance) {
            case SEAWORTHY_VESSELS -> ShippingCapability.SEAWORTHY_10;
            case OCEAN_NAVIGATION -> ShippingCapability.OCEAN_1;
            default -> self.getShips();
        };
        var actor = self.getId();
        var players = new HashMap<>(board.getPlayers());
        players.put(actor, new BoardPlayerProfile(actor, board.player(actor).getCapital(),
            owned, ships, false));
        var after = new BoardRulesContext(board.getConfiguration(), board.getBoard(),
            players, Map.of(), List.of(), true);
        int opened = 0;
        int funded = 0;
        double best = 0;
        for (var market : closedMarkets) {
            if (!reachable(after, market)) continue;
            opened++;
            if (market.getMarketNumber() > self.getPoolTokens()) continue;
            funded++;
            double value = view.getCatalog().getCommodities().stream()
                .filter(c -> market.getCommodities().contains(c.getId()))
                .mapToDouble(c -> c.getBaseValue()).sum();
            best = Math.max(best, value / market.getMarketNumber());
        }
        return new Access(opened, funded, best);
    }

    private boolean reachable(BoardRulesContext context, ProvinceDefinition market) {
        var actor = self.getId();
        if (ExpansionReach.INSTANCE.routesTo(context, actor, market.getId()).isEmpty()) return false;
        int required = market.getMarketNumber();
        try {
            return BoardPlacementRules.INSTANCE.evaluate(
                context, actor, market.getId(), required, required) instanceof PlacementPlan.Peaceful;
        } catch (Exception blocked) {
            // A topological route can still lack shipping capacity or an overseas slot.
            if (blocked instanceof RuleViolation violation
                    && (violation.getCode() == ViolationCode.SHIPPING_CAPACITY_EXCEEDED
                    || violation.getCode() == ViolationCode.OVERSEAS_LIMIT_EXCEEDED)) {
                return false;
            }
            throw blocked;
        }
    }

    /** Restore only public pieces for the current rules. No deck, hidden holdings or game state. */
    private static BoardRulesContext publicBoard(GameView view) {
        var catalog = new CatalogConfiguration(view.getPlayers().size(), view.getRules(),
            CatalogVersion.Companion.fromWire(view.getCatalog().getDataVersion()));
        var pieces = new LinkedHashMap<ProvinceId, ProvincePieces>();
        for (var province : view.getBoard()) {
            var marker = province.getMarker();
            if (marker != null) {
                pieces.put(province.getId(), new ProvincePieces.Marker(
                    marker.getOwner(), marker.getSide(), false));
            } else {
                var tokens = new LinkedHashMap<PlayerId, TokenHolding>();
                for (var token : province.getTokens()) {
                    tokens.put(token.getOwner(), new TokenHolding(token.getColoured(), token.getWhite()));
                }
                pieces.put(province.getId(), new ProvincePieces.Tokens(ExtensionsKt.toPersistentMap(tokens)));
            }
        }
        var board = new BoardState(ExtensionsKt.toPersistentMap(pieces), catalog.getMap());
        var profiles = new LinkedHashMap<PlayerId, BoardPlayerProfile>();
        for (var player : view.getPlayers()) {
            profiles.put(player.getId(), new BoardPlayerProfile(player.getId(),
                new ProvinceId(player.getCapital()), player.getAdvances(), player.getShips(),
                player.getMisery() == MiseryStep.CHAOS));
        }
        return new BoardRulesContext(catalog, board, profiles, Map.of(), List.of(), true);
    }
}
