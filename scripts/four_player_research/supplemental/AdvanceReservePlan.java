import dev.aragos.aor.*;
import dev.aragos.aor.ai.BotCandidate;
import dev.aragos.aor.ai.BotObservation;
import java.util.*;

/** Pilot overlay. Receives the focal player's full view only at the bid boundary. */
final class AdvanceReservePlan {
    private record Reserve(AdvanceId advance, int amount, int loss, int gain) {}
    private record Move(ExpansionOfferView offer, BotCandidate option) {}
    private final boolean bidArm;
    private final boolean routeArm;
    private final Map<String, Integer> counts = new TreeMap<>();
    private AdvanceId target;
    private boolean seenAffordable;
    private ProvinceId proposedRoute;
    private ProvinceId chosenRoute;

    AdvanceReservePlan(String config, boolean bids, boolean follow) {
        if (!config.equals("reserve-retain-v1")) throw new IllegalArgumentException("Unknown supplemental policy");
        bidArm = bids;
        routeArm = follow;
    }

    Map<String, Integer> metrics() { return Map.copyOf(counts); }
    List<String> plannedDestinations() { return proposedRoute == null ? List.of() : List.of(proposedRoute.getValue()); }
    private void count(String metric) { counts.merge(metric, 1, Integer::sum); }

    String choose(GameView view, BotObservation observation, String hard) {
        var id = new PlayerId(observation.getPlayerId());
        var self = view.getPlayers().stream().filter(p -> p.getId().equals(id)).findFirst().orElseThrow();
        return switch (observation.getDecision()) {
            case "buy-tokens" -> {
                closeTurn(view, self);
                yield reserve(view, observation, self, hard);
            }
            case "purchase-advances" -> {
                if (target != null && !seenAffordable && view.getAdvanceOffers().stream()
                        .anyMatch(a -> a.getAdvance() == target && a.getUnavailableReason() == null)) {
                    seenAffordable = true;
                    count("reservedAdvanceAvailableAtPurchase");
                }
                yield hard;
            }
            case "expand" -> retention(view, observation, self, hard);
            default -> hard;
        };
    }

    void finish(GameView view, PlayerId id) {
        closeTurn(view, view.getPlayers().stream().filter(p -> p.getId().equals(id)).findFirst().orElseThrow());
    }

    private void closeTurn(GameView view, PlayerView self) {
        if (target != null && self.getAdvances().contains(target)) count("reservedAdvanceAcquired");
        if (chosenRoute != null && view.getBoard().stream().anyMatch(p -> p.getId().equals(chosenRoute)
                && p.getMarker() != null && p.getMarker().getOwner().equals(self.getId()))) count("chosenMarketRetained");
        target = null;
        proposedRoute = null;
        chosenRoute = null;
        seenAffordable = false;
    }

    private String reserve(GameView view, BotObservation observation, PlayerView self, String hard) {
        count("tokenDecisions");
        var quotes = view.getTokenPurchaseOffers();
        var normal = quotes.stream().filter(q -> hard.equals("buy-tokens " + q.getAmount())).findFirst().orElse(null);
        if (normal == null || normal.getAmount() <= 0) return hard;
        var legal = new HashSet<String>();
        observation.getCandidates().forEach(c -> legal.add(c.getCommand()));
        Reserve best = null;
        for (var offer : view.getAdvanceOffers()) {
            var price = offer.getPrice();
            var breakdown = offer.getPriceBreakdown();
            if (offer.getUnavailableReason() != null || price == null || breakdown == null
                    || normal.getCashAfter() >= price || breakdown.getMiseryAfter().getValue() == null
                    || breakdown.getMiseryBefore().getValue() == null) continue;
            int gain = breakdown.getBaseCost() - price + breakdown.getMiseryBefore().getValue()
                    - breakdown.getMiseryAfter().getValue();
            if (self.getAdvances().contains(AdvanceId.INTEREST_PROFIT)) gain -= price;
            if (gain <= 12) continue;
            for (var q : quotes) {
                int delta = normal.getAmount() - q.getAmount();
                if (delta <= 0 || delta > 6 || q.getAmount() < 0 || gain <= 3 * delta
                        || q.getCashAfter() < price + view.getStabilizationCost()
                        || !legal.contains("buy-tokens " + q.getAmount())) continue;
                var candidate = new Reserve(offer.getAdvance(), q.getAmount(), delta, gain);
                if (best == null || candidate.gain() > best.gain()
                        || candidate.gain() == best.gain() && (delta < best.loss()
                        || delta == best.loss() && offer.getAdvance().getLetter() < best.advance().getLetter())) best = candidate;
            }
        }
        if (best == null) return hard;
        target = best.advance();
        count("reserveTriggers");
        counts.merge("proposedTokenSavings", best.loss(), Integer::sum);
        return bidArm ? "buy-tokens " + best.amount() : hard;
    }

    private String retention(GameView view, BotObservation obs, PlayerView self, String hard) {
        count("expandDecisions");
        if (proposedRoute != null || !(hard.startsWith("attack ") || hard.startsWith("place "))) return hard;
        var candidates = new HashMap<String, BotCandidate>();
        obs.getCandidates().forEach(c -> candidates.put(c.getCommand(), c));
        var moves = new ArrayList<Move>();
        Move normal = null;
        for (var offer : view.getExpansionOffers()) {
            if (!offer.getEstablishesMarker() || offer.getRequiredTokens() < 1 || !offer.getBlockers().isEmpty()) continue;
            String command = switch (offer.getPrimaryAction()) {
                case ATTACK -> "attack " + offer.getDestination();
                case PLACE -> "place " + offer.getRequiredTokens() + " " + offer.getDestination();
                default -> "";
            };
            var option = candidates.get(command);
            if (option == null) continue;
            var move = new Move(offer, option);
            moves.add(move);
            if (command.equals(hard)) normal = move;
        }
        if (normal == null) return hard;
        var order = view.getTurnOrder();
        int ownSlot = order.indexOf(self.getId());
        if (ownSlot < 0) return hard;
        var later = view.getPlayers().stream().filter(p -> p.getPoolAvailable()
                && order.indexOf(p.getId()) > ownSlot).toList();
        if (later.isEmpty()) return hard;
        var definitions = new HashMap<ProvinceId, ProvinceDefinition>();
        view.getCatalog().getProvinces().forEach(p -> definitions.put(p.getId(), p));
        var original = definitions.get(normal.offer().getDestination());
        if (later.stream().noneMatch(rival -> exposed(view, self, rival, original))) return hard;
        count("credibleRetakeExposures");
        final Move incumbent = normal;
        var safe = moves.stream().filter(m -> m.offer().getPrimaryAction() == ExpansionAction.PLACE
                && !m.offer().getDestination().equals(original.getId())
                && m.offer().getRequiredTokens() <= incumbent.offer().getRequiredTokens()
                && commodity(m) >= 0.9 * commodity(incumbent))
                .filter(m -> {
                    var def = definitions.get(m.offer().getDestination());
                    return later.stream().allMatch(p -> lacksAccess(p, def) || p.getPoolTokens() < def.getMarketNumber());
                })
                .min(Comparator.comparingDouble(AdvanceReservePlan::commodity).reversed()
                        .thenComparingInt(m -> m.offer().getRequiredTokens())
                        .thenComparing(m -> m.offer().getDestination().getValue()));
        if (safe.isEmpty()) return hard;
        count("retentionTriggers");
        var replacement = safe.orElseThrow();
        proposedRoute = replacement.offer().getDestination();
        chosenRoute = routeArm ? proposedRoute : original.getId();
        return routeArm ? replacement.option().getCommand() : hard;
    }

    private static boolean lacksAccess(PlayerView rival, ProvinceDefinition target) {
        return target.getAccess().stream().anyMatch(rule -> !rule.isSatisfiedBy(rival.getAdvances()));
    }

    private static double commodity(Move move) { return move.option().getFeatures().getOrDefault("commodity", 0.0); }

    private static boolean exposed(GameView view, PlayerView self, PlayerView rival, ProvinceDefinition target) {
        if (rival.getStockMarkers() == 0 || lacksAccess(rival, target)) return false;
        var id = target.getId();
        int defense = target.getMarketNumber() * (id.getValue().equals(self.getCapital()) ? 2 : 1);
        long supports = view.getCatalog().getSatelliteSupports().stream().filter(s -> s.getMarket().equals(id)).count();
        if (rival.getPoolTokens() < target.getMarketNumber() + defense + supports + 6) return false;
        var neighbors = new HashSet<ProvinceId>();
        for (var border : view.getCatalog().getLandBorders()) {
            if (border.getFirst().equals(id)) neighbors.add(border.getSecond());
            if (border.getSecond().equals(id)) neighbors.add(border.getFirst());
        }
        if (neighbors.stream().anyMatch(n -> n.getValue().equals(rival.getCapital()))) return true;
        return view.getBoard().stream().anyMatch(p -> neighbors.contains(p.getId()) &&
                (p.getMarker() != null && p.getMarker().getOwner().equals(rival.getId())
                        && p.getMarker().getSide() == PieceSide.COLOURED
                || p.getTokens().stream().anyMatch(t -> t.getOwner().equals(rival.getId()) && t.getColoured() > 0)));
    }
}
