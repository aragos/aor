import com.fasterxml.jackson.databind.JsonNode;

import dev.aragos.aor.CardChoiceKind;
import dev.aragos.aor.CardChoice;
import dev.aragos.aor.CardCommand;
import dev.aragos.aor.ContestedExpansionProspectView;
import dev.aragos.aor.Entry;
import dev.aragos.aor.GameState;
import dev.aragos.aor.ProvinceId;
import dev.aragos.aor.ProvincePieces;
import dev.aragos.aor.Stage;
import dev.aragos.aor.TextCodec;
import dev.aragos.aor.EconomyTables;
import dev.aragos.aor.ExpansionOfferView;
import dev.aragos.aor.ExpansionAction;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.AgreementOperation;
import dev.aragos.aor.AgreementRequest;
import dev.aragos.aor.BotAgreementSeat;
import dev.aragos.aor.ai.BotCandidate;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Paired offline comparison using the same released arena, sealed prompts and referee. */
public final class ResearchPair {
    private static final String MARKET_VERSION = "aor-hard-2026-12-07-1";

    private static ExpansionOfferView attackOffer(ReleasedHard.Decision work, String attack) {
        var destination = attack.substring("attack ".length());
        return work.view().getExpansionOffers().stream()
                .filter(offer -> offer.getDestination().getValue().equals(destination))
                .findFirst()
                .orElse(null);
    }

    /** Spend the first-card price on a draw while there are still ordinary turns to use it. */
    private static final class ExpansionCardBeforeAttack {
        static String choose(ReleasedHard.Decision work, String hard, int threshold) {
            var view = work.view();
            if (!hard.startsWith("attack ") || !work.observation().getDecision().equals("expand")
                    || view.getEndingTriggered() || view.getCurrentEpoch() >= 3
                    || !Integer.valueOf(EconomyTables.INSTANCE.expansionCardCost(0))
                            .equals(view.getExpansionCardCost())
                    || !offered(work, "buy-expansion-card")) return hard;
            var attack = attackOffer(work, hard);
            if (attack == null || attack.getCompetitionWinProbability() == null) return hard;
            return attack.getCompetitionWinProbability() * 100 < threshold
                    ? "buy-expansion-card" : hard;
        }
    }

    /** Both alternatives use the focal seat's legal offers and public information only. */
    private static final class MarketInitiative {
        static PlayerId rival(ReleasedHard.Decision work) {
            var actor = work.observation().getPlayerId();
            return work.view().getScores().stream()
                    .filter(score -> !score.getPlayer().getValue().equals(actor) && score.getTotal() != null)
                    .max(java.util.Comparator.comparingInt(score -> score.getTotal()))
                    .map(dev.aragos.aor.ScoreView::getPlayer).orElse(null);
        }

        static String afterTiedRival(ReleasedHard.Decision work, String hard) {
            if (!hard.startsWith("choose-turn-position ")) return hard;
            var rival = rival(work);
            if (rival == null) return hard;
            int index = work.view().getProvisionalTieOrder().indexOf(rival);
            if (index < 0) return hard;
            int ordinary = Integer.parseInt(hard.substring("choose-turn-position ".length()));
            String later = "choose-turn-position " + (index + 2);
            return ordinary <= index + 1 && offered(work, later) ? later : hard;
        }

        static String bidPastRival(ReleasedHard.Decision work, String hard, int premium) {
            if (!hard.startsWith("buy-tokens ")) return hard;
            var view = work.view();
            var rival = rival(work);
            var past = view.getPastTokenPurchases();
            if (rival == null || past.size() < 2 || view.getExpansionForecast() == null) return hard;
            var last = past.getLast().get(rival);
            if (last == null || last < 0 || !last.equals(past.get(past.size() - 2).get(rival))) return hard;
            int normal = Integer.parseInt(hard.substring("buy-tokens ".length()));
            int bid = last + 1;
            if (normal < 0 || normal >= bid || bid - normal > premium) return hard;
            String command = "buy-tokens " + bid;
            if (!offered(work, command)) return hard;
            var quote = view.getTokenPurchaseOffers().stream().filter(q -> q.getAmount() == bid)
                    .findFirst().orElse(null);
            if (quote == null || quote.getCashAfter() < view.getStabilizationCost()) return hard;
            var targets = new java.util.HashSet<dev.aragos.aor.ProvinceId>();
            for (var province : view.getBoard()) {
                if (province.getMarker() != null && rival.equals(province.getMarker().getOwner()))
                    targets.add(province.getId());
            }
            return view.getExpansionForecast().getContestedMarkets().stream().anyMatch(target ->
                    targets.contains(target.getDestination()) && target.getRequiredTokens() <= quote.getPoolAfter())
                    ? command : hard;
        }
    }

    private static boolean offered(ReleasedHard.Decision work, String command) {
        return work.observation().getCandidates().stream()
                .anyMatch(option -> option.getCommand().equals(command));
    }

    static String choose(JsonNode rule, ReleasedHard.Decision work, String hard) {
        int threshold = rule.required("threshold").intValue();
        var obs = work.observation();
        var view = work.view();
        if (rule.has("epoch") && rule.get("epoch").intValue() != view.getCurrentEpoch()) return hard;
        return switch (rule.required("family").textValue()) {
            case "after-tied-rival" -> MarketInitiative.afterTiedRival(work, hard);
            case "bid-past-rival" -> MarketInitiative.bidPastRival(work, hard, threshold);
            case "payout-return-floor" -> hard;
            case "card-cash-reserve" -> {
                if (!hard.equals("buy-card")
                        || view.getCardPurchaseOffer() == null
                        || !offered(work, "pass")) yield hard;
                int remaining = obs.getAvailableCash() - view.getCardPurchaseOffer().getCost();
                yield remaining < view.getStabilizationCost() + threshold ? "pass" : hard;
            }
            case "cash-card-surplus" -> {
                if (!obs.getDecision().equals("buy-card")
                        || !hard.equals("pass")
                        || view.getCardPurchaseOffer() == null
                        || !offered(work, "buy-card")) yield hard;
                int remaining = obs.getAvailableCash() - view.getCardPurchaseOffer().getCost();
                yield remaining >= view.getStabilizationCost() + threshold ? "buy-card" : hard;
            }
            case "commodity-pay-now" -> {
                if (!obs.getDecision().equals("play-cards") || !hard.equals("pass")) yield hard;
                var self = new PlayerId(obs.getPlayerId());
                int best = threshold - 1;
                String selected = hard;
                for (var offer : view.getCardOffers())
                    for (var choice : offer.getChoices()) {
                        if (choice.getKind() != CardChoiceKind.COMMODITY
                                || choice.getCommand() == null
                                || !offered(work, choice.getCommand())) continue;
                        int gain = 0;
                        int largestRival = 0;
                        for (var delta : choice.getCashChanges()) {
                            int payout = delta.getAfter() - delta.getBefore();
                            if (self.equals(delta.getPlayer())) gain = payout;
                            else largestRival = Math.max(largestRival, payout);
                        }
                        if (gain - largestRival > best) {
                            best = gain - largestRival;
                            selected = choice.getCommand();
                        }
                    }
                yield selected;
            }
            case "peaceful-market" -> {
                if (!obs.getDecision().equals("expand") || !hard.startsWith("attack ")) yield hard;
                var destination = hard.substring("attack ".length()).split(" ")[0];
                var normal =
                        view.getExpansionOffers().stream()
                                .filter(o -> o.getDestination().getValue().equals(destination))
                                .findFirst()
                                .orElse(null);
                if (normal == null
                        || normal.getCompetitionWinProbability() == null
                        || normal.getCompetitionWinProbability() * 100 >= threshold) yield hard;
                var options = new HashMap<String, BotCandidate>();
                obs.getCandidates().forEach(c -> options.put(c.getCommand(), c));
                String best = hard;
                double value = Double.NEGATIVE_INFINITY;
                for (var offer : view.getExpansionOffers()) {
                    if (offer.getPrimaryAction() != ExpansionAction.PLACE
                            || !offer.getEstablishesMarker()
                            || !offer.getBlockers().isEmpty()
                            || offer.getRequiredTokens() > normal.getRequiredTokens()) continue;
                    String command =
                            "place " + offer.getRequiredTokens() + " " + offer.getDestination();
                    var legal = options.get(command);
                    if (legal == null) continue;
                    if (rule.has("minIncomeGain")
                            && (offer.getIncomeBefore() == null || offer.getIncomeAfter() == null
                                    || offer.getIncomeAfter() - offer.getIncomeBefore()
                                            < rule.get("minIncomeGain").intValue())) continue;
                    double gain =
                            legal.getFeatures().getOrDefault("planning.heldCommodity", 0d)
                                    + legal.getFeatures()
                                            .getOrDefault("planning.marketMarkerIncome", 0d);
                    if (gain > value) {
                        value = gain;
                        best = command;
                    }
                }
                yield best;
            }
            case "expansion-card-before-attack" ->
                    ExpansionCardBeforeAttack.choose(work, hard, threshold);
            default -> throw new IllegalArgumentException("Unknown research family");
        };
    }

    static AgreementRequest chooseAgreement(JsonNode rule, BotAgreementSeat work, AgreementRequest baseline) {
        if (!rule.required("family").textValue().equals("payout-return-floor")) return baseline;
        boolean counter = baseline.getOperation() == AgreementOperation.COUNTER;
        if (!counter && baseline.getOperation() != AgreementOperation.ACCEPT) return baseline;
        var offer = work.getTable().getOffers().stream()
                .filter(o -> o.getId().equals(baseline.getOfferId())).findFirst().orElseThrow();
        int floor = switch (counter ? offer.getSize() : offer.getReturnSize()) {
            case LOW -> 1;
            case MEDIUM -> offer.getScale().getMediumFrom();
            case HIGH -> offer.getScale().getHighFrom();
        };
        if (floor >= rule.required("threshold").intValue()) return baseline;
        return new AgreementRequest(baseline.getOperationId(), baseline.getExpectedRevision(), AgreementOperation.DECLINE,
                null, null, null, offer.getId(), null, baseline.getExpectedAgreementVersion());
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> firstAgreementChange(Map<String,Object> original, Map<String,Object> changed,
                                                            String focalId) {
        var a = (List<Map<String,Object>>) original.get("negotiations");
        var b = (List<Map<String,Object>>) changed.get("negotiations");
        for (int i = 0; i < Math.min(a.size(), b.size()); i++) {
            var left = a.get(i);
            var right = b.get(i);
            if (!left.get("seat").equals(right.get("seat")) || !left.get("prefix").equals(right.get("prefix"))
                    || !left.get("ordinary").equals(right.get("ordinary")))
                throw new IllegalStateException("Unmatched seat, discussion prefix or ordinary reply");
            if (left.get("selected").equals(right.get("selected"))) continue;
            if (!left.get("seat").equals(focalId))
                throw new IllegalStateException("A companion made the first agreement intervention");
            return Map.of("prefix", original.get("preDigest"), "discussionPrefix", left.get("prefix"),
                    "decision", "agreement", "turn", original.get("turn"), "seat", focalId,
                    "ordinary", left.get("selected"), "candidate", right.get("selected"),
                    "unchangedCompanions", Map.of());
        }
        if (a.size() != b.size() || !original.get("discussionDigest").equals(changed.get("discussionDigest")))
            throw new IllegalStateException("Unattributed public agreement divergence");
        return null;
    }

    /* Observe completed arms only. The tracked province is fixed from the common pre-bid board. */
    private static Map<String, Object> marketTrace(GameState state, List<String> entries,
            int turn, PlayerId focal, PlayerId rival) {
        var trace = new LinkedHashMap<String, Object>();
        var payouts = new java.util.ArrayList<Map<String, Object>>();
        ProvinceId target = null;
        java.util.Set<dev.aragos.aor.Commodity> goods = java.util.Set.of();
        boolean selected = false;
        int captures = 0;
        int losses = 0;
        for (String line : entries) {
            var entry = TextCodec.INSTANCE.parse(line);
            if (java.util.Objects.equals(state.getTurnNumber(), turn)) {
                if (!selected && state.getStage() == Stage.TOKEN_PURCHASE) {
                    var view = state.viewForDecision(focal);
                    var forecast = view.getExpansionForecast();
                    if (forecast != null) {
                        selected = true;
                        var preBid = state;
                        target = forecast.getContestedMarkets().stream()
                                .filter(p -> rival.getValue().equals(ownerName(preBid, p.getDestination())))
                                .min(java.util.Comparator.comparingInt(ContestedExpansionProspectView::getRequiredTokens)
                                        .thenComparing(p -> p.getDestination().getValue()))
                                .map(ContestedExpansionProspectView::getDestination).orElse(null);
                        if (target != null) {
                            for (var province : view.getCatalog().getProvinces())
                                if (target.equals(province.getId())) goods = java.util.Set.copyOf(province.getCommodities());
                            trace.put("market", target.getValue());
                        }
                    }
                }
                if (state.getStage() == Stage.EXPANSION && !state.getTurnOrder().isEmpty())
                    trace.putIfAbsent("order", state.getTurnOrder().stream().map(PlayerId::getValue).toList());
                if (target != null && entry instanceof Entry.Action action) {
                    if (state.getStage() == Stage.EXPANSION && focal.equals(action.getActor())
                            && !trace.containsKey("available")) {
                        var offers = state.viewForDecision(focal).getExpansionOffers();
                        if (!offers.isEmpty()) {
                            trace.put("order", state.getTurnOrder().stream().map(PlayerId::getValue).toList());
                            var province = target;
                            var offered = offers.stream().filter(o -> province.equals(o.getDestination())
                                    && o.getBlockers().isEmpty() && o.getRequiredTokens() > 0).findFirst();
                            trace.put("available", offered.isPresent());
                            offered.ifPresent(o -> trace.put("attackChance", o.getCompetitionWinProbability()));
                        }
                    }
                    if (action.getCommand() instanceof CardCommand.PlayCard card
                            && card.getChoice() instanceof CardChoice.CommodityChoice choice
                            && goods.contains(choice.getCommodity())) {
                        payouts.add(Map.of("commodity", choice.getCommodity().name(),
                                "owner", ownerName(state, target)));
                    }
                }
                var after = state.step(entry);
                if (target != null) {
                    boolean beforeOwned = focal.getValue().equals(ownerName(state, target));
                    boolean nowOwned = focal.getValue().equals(ownerName(after, target));
                    if (!beforeOwned && nowOwned) captures++;
                    if (beforeOwned && !nowOwned) losses++;
                }
                state = after;
                if (!java.util.Objects.equals(state.getTurnNumber(), turn)) break;
            } else {
                state = state.step(entry);
            }
        }
        if (target != null) {
            trace.put("captures", captures);
            trace.put("losses", losses);
            trace.put("commodityPlays", payouts);
        }
        return trace;
    }

    private static String ownerName(GameState state, ProvinceId province) {
        var pieces = state.getBoard().getPieces().get(province);
        return pieces instanceof ProvincePieces.Marker marker ? marker.getOwner().getValue() : "unowned";
    }

    static JsonNode parameters(JsonNode req) {
        var game = req.required("game").deepCopy();
        String expected = req.required("version").textValue();
        int count = game.required("count").intValue();
        var params = (com.fasterxml.jackson.databind.node.ObjectNode) game;
        var adopters = params.putArray("adopters");
        if (MARKET_VERSION.equals(expected)) {
            if (req.required("market").booleanValue())
                for (int i = 0; i < count; i++) adopters.add(i);
        } else if (ReleasedHard.SURPLUS_VERSION.equals(expected)) {
            params.put("cardSurplus", true);
        } else if (!ReleasedHard.model(count).version().equals(expected))
            throw new IllegalArgumentException(
                    "The registered released controller requires an updated arena");
        params.put("trace", true);
        return params;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> pair(CampaignArena arena, JsonNode req) throws Exception {
        var params = parameters(req);
        int focal = params.required("seat").intValue();
        int count = params.required("count").intValue();
        var control = arena.play(params);
        var rule = req.required("rule");
        PlayerId[] initiativeRival = {null};
        var challenger =
                arena.play(
                        params,
                        new CampaignArena.Controller() {
                            public String choose(int seat, ReleasedHard.Decision work, String hard) {
                                if (seat != focal) return hard;
                                String choice = ResearchPair.choose(rule, work, hard);
                                if (!choice.equals(hard) && initiativeRival[0] == null
                                        && (hard.startsWith("buy-tokens ") || hard.startsWith("choose-turn-position ")))
                                    initiativeRival[0] = MarketInitiative.rival(work);
                                return choice;
                            }

                            public AgreementRequest chooseAgreement(BotAgreementSeat work, AgreementRequest baseline) {
                                return work.getSeat().getValue().equals("p" + (focal + 1))
                                        ? ResearchPair.chooseAgreement(rule, work, baseline) : baseline;
                            }
                        });
        var left = (List<Map<String, Object>>) control.get("batches");
        var right = (List<Map<String, Object>>) challenger.get("batches");
        Map<String, Object> first = null;
        for (int i = 0; i < Math.min(left.size(), right.size()); i++) {
            var original = left.get(i);
            var changed = right.get(i);
            if (!original.get("preDigest").equals(changed.get("preDigest"))
                    || !original.get("decision").equals(changed.get("decision")))
                throw new IllegalStateException(
                        "Unequal prefixes before the declared intervention");
            first = firstAgreementChange(original, changed, "p" + (focal + 1));
            if (first != null) break;
            var a = (List<Map<String, Object>>) original.get("moves");
            var b = (List<Map<String, Object>>) changed.get("moves");
            if (a.size() != b.size()) throw new IllegalStateException("Unequal sealed batch size");
            var rivals = new LinkedHashMap<String, Object>();
            for (int seatIndex = 0; seatIndex < a.size(); seatIndex++) {
                var old = a.get(seatIndex);
                var next = b.get(seatIndex);
                if (!old.get("seat").equals(next.get("seat"))
                        || !old.get("hard").equals(next.get("hard")))
                    throw new IllegalStateException("Pre-reveal ordinary commands differ");
                if (!old.get("seat").equals(focal))
                    rivals.put("p" + (1 + (int) old.get("seat")), old.get("selected"));
                if (old.get("selected").equals(next.get("selected"))) continue;
                if (!old.get("seat").equals(focal))
                    throw new IllegalStateException("Companion changed at intervention");
                first =
                        new LinkedHashMap<>(
                                Map.of(
                                        "prefix",
                                        original.get("preDigest"),
                                        "discussionPrefix",
                                        original.get("discussionDigest"),
                                        "decision",
                                        original.get("decision"),
                                        "turn",
                                        original.get("turn"),
                                        "ordinary",
                                        old.get("selected"),
                                        "candidate",
                                        next.get("selected")));
            }
            if (first != null) {
                first.put("unchangedCompanions", rivals);
                break;
            }
        }
        if (first == null && (!control.get("commandDigest").equals(challenger.get("commandDigest"))
                || !control.get("discussionDigest").equals(challenger.get("discussionDigest"))))
            throw new IllegalStateException(
                    "Unequal terminal traces without a policy action change");
        var result = new LinkedHashMap<String, Object>();
        result.put("game", req.required("game"));
        result.put("rule", rule);
        result.put("market", req.required("market"));
        result.put("version", req.required("version"));
        result.put("asset", ReleasedHard.model(count).digest());
        result.put("first", first);
        if (first != null && initiativeRival[0] != null) {
            var actor = new PlayerId("p" + (focal + 1));
            int turn = ((Number) first.get("turn")).intValue();
            result.put("marketAccess", Map.of("turn", turn, "actor", actor.getValue(),
                    "rival", initiativeRival[0].getValue(),
                    "control", marketTrace(arena.replayStart(), (List<String>) control.get("replay"),
                            turn, actor, initiativeRival[0]),
                    "candidate", marketTrace(arena.replayStart(), (List<String>) challenger.get("replay"),
                            turn, actor, initiativeRival[0])));
        }
        result.put("control", control.get("winShare"));
        result.put("candidate", challenger.get("winShare"));
        result.put("incumbentBidOpportunities", control.get("bidOpportunities"));
        result.put("incumbentChangedBids", control.get("changedBids"));
        result.put("incumbentFirstChange", control.get("firstChange"));
        result.put("controlDigest", control.get("commandDigest"));
        result.put("candidateDigest", challenger.get("commandDigest"));
        result.put("controlDiscussionDigest", control.get("discussionDigest"));
        result.put("candidateDiscussionDigest", challenger.get("discussionDigest"));
        result.put("controlAgreementCounts", control.get("agreementCounts"));
        result.put("candidateAgreementCounts", challenger.get("agreementCounts"));
        return result;
    }

    public static void main(String[] args) throws Exception {
        var assets = Path.of(args[0]);
        var arenas = new HashMap<Integer, CampaignArena>();
        try (var reader = new BufferedReader(new InputStreamReader(System.in))) {
            for (String line; (line = reader.readLine()) != null; ) {
                var request = CampaignArena.JSON.readTree(line);
                int count = request.required("game").required("count").intValue();
                if (!arenas.containsKey(count)) arenas.put(count, new CampaignArena(count, assets));
                System.out.println(
                        CampaignArena.JSON.writeValueAsString(pair(arenas.get(count), request)));
            }
        }
    }
}
