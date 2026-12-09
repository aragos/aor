import com.fasterxml.jackson.databind.JsonNode;

import dev.aragos.aor.CardChoiceKind;
import dev.aragos.aor.EconomyTables;
import dev.aragos.aor.ExpansionAction;
import dev.aragos.aor.ExpansionOfferView;
import dev.aragos.aor.PlayerId;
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
            case "expansion-card-before-attack" ->
                    ExpansionCardBeforeAttack.choose(work, hard, threshold);
            case "peaceful-market" -> {
                if (!obs.getDecision().equals("expand") || !hard.startsWith("attack ")) yield hard;
                var normal = attackOffer(work, hard);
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
            default -> throw new IllegalArgumentException("Unknown research family");
        };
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
        var challenger =
                arena.play(
                        params,
                        (seat, work, hard) -> seat == focal ? choose(rule, work, hard) : hard);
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
        if (first == null && !control.get("commandDigest").equals(challenger.get("commandDigest")))
            throw new IllegalStateException(
                    "Unequal terminal traces without a policy action change");
        var result = new LinkedHashMap<String, Object>();
        result.put("game", req.required("game"));
        result.put("rule", rule);
        result.put("market", req.required("market"));
        result.put("version", req.required("version"));
        result.put("asset", ReleasedHard.model(count).digest());
        result.put("first", first);
        result.put("control", control.get("winShare"));
        result.put("candidate", challenger.get("winShare"));
        result.put("incumbentBidOpportunities", control.get("bidOpportunities"));
        result.put("incumbentChangedBids", control.get("changedBids"));
        result.put("incumbentFirstChange", control.get("firstChange"));
        result.put("controlDigest", control.get("commandDigest"));
        result.put("candidateDigest", challenger.get("commandDigest"));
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
