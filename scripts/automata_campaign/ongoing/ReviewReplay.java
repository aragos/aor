import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import dev.aragos.aor.AgreementOperation;
import dev.aragos.aor.AgreementRequest;
import dev.aragos.aor.BotAgreementSeat;
import dev.aragos.aor.ExpansionAction;
import dev.aragos.aor.ai.BotCandidate;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Replays closed deals on their original arena and forks single focal choices by ordinal. */
public final class ReviewReplay {
    private static List<String> commands(ReleasedHard.Decision work) {
        return work.observation().getCandidates().stream().map(BotCandidate::getCommand).toList();
    }

    private static Map<String, Object> position(
            int index, ReleasedHard.Decision work, String hard, JsonNode rule) {
        var view = work.view();
        var obs = work.observation();
        String candidate = ResearchPair.choose(rule, work, hard);
        var quotes = new ArrayList<Map<String, Object>>();
        for (var offer : view.getExpansionOffers()) {
            String command = switch (offer.getPrimaryAction()) {
                case PLACE -> "place " + offer.getRequiredTokens() + " " + offer.getDestination();
                case ATTACK -> "attack " + offer.getDestination();
                default -> "";
            };
            if (!command.equals(hard) && !command.equals(candidate)
                    && (offer.getPrimaryAction() != ExpansionAction.PLACE
                            || !offer.getEstablishesMarker() || !offer.getBlockers().isEmpty())) {
                continue;
            }
            var quote = new LinkedHashMap<String, Object>();
            quote.put("command", command);
            quote.put("tokens", offer.getRequiredTokens());
            quote.put("market", offer.getEstablishesMarker());
            quote.put("winProbability", offer.getCompetitionWinProbability());
            quote.put("incomeGain", offer.getIncomeAfter() == null || offer.getIncomeBefore() == null
                    ? null : offer.getIncomeAfter() - offer.getIncomeBefore());
            quotes.add(quote);
        }
        var legal = commands(work);
        var shown = new ArrayList<String>();
        shown.add(hard);
        if (!hard.equals(candidate)) shown.add(candidate);
        for (var quote : quotes) {
            String command = (String) quote.get("command");
            if (legal.contains(command) && !shown.contains(command)) shown.add(command);
        }
        legal.stream().filter(command -> !shown.contains(command)).limit(8).toList()
                .forEach(shown::add);
        var result = new LinkedHashMap<String, Object>();
        result.put("ordinal", index);
        result.put("turn", view.getTurnNumber());
        result.put("epoch", view.getCurrentEpoch());
        result.put("decision", obs.getDecision());
        result.put("hard", hard);
        result.put("candidate", candidate);
        result.put("cash", obs.getAvailableCash());
        result.put("tokens", obs.getAvailableTokens());
        result.put("stabilization", view.getStabilizationCost());
        result.put("expansionCardPrice", view.getExpansionCardCost());
        result.put("cardPrice", view.getCardPurchaseOffer() == null
                ? null : view.getCardPurchaseOffer().getCost());
        result.put("hand", view.getHand().stream().map(card -> card.getDefinition().getId()).toList());
        result.put("publicContext", obs.getContext());
        result.put("options", shown.stream().limit(24).toList());
        result.put("expansionQuotes", quotes.stream().limit(24).toList());
        return result;
    }

    private static Map<String, Object> terminal(Map<String, Object> game) {
        return Map.of("winShare", game.get("winShare"), "scores", game.get("scores"),
                "digest", game.get("commandDigest"), "discussionDigest", game.get("discussionDigest"));
    }

    private static Map<String, Object> run(CampaignArena arena, JsonNode req) throws Exception {
        var params = (ObjectNode) ResearchPair.parameters(req);
        // The arena computes the same command digest without retaining a full history.
        params.put("trace", false);
        var rule = req.required("rule");
        int focal = params.required("seat").intValue();
        String decision = switch (rule.required("family").textValue()) {
            case "cash-card-surplus", "card-cash-reserve" -> "buy-card";
            case "commodity-pay-now" -> "play-cards";
            case "payout-return-floor" -> "agreement";
            case "peaceful-market", "expansion-card-before-attack" -> "expand";
            default -> throw new IllegalArgumentException("Unknown review rule family");
        };
        var positions = new ArrayList<Map<String, Object>>();
        int[] ordinal = {0};
        boolean fork = req.has("override");
        var override = req.path("override");
        boolean[] applied = {false};
        var result = arena.play(params, new CampaignArena.Controller() {
            public String choose(int seat, ReleasedHard.Decision work, String hard) {
                if (seat != focal || !work.observation().getDecision().equals(decision)) return hard;
                int index = ordinal[0]++;
                if (!fork) {
                    positions.add(position(index, work, hard, rule));
                    return hard;
                }
                if (index != override.required("ordinal").intValue()) return hard;
                String command = override.required("command").textValue();
                if (hard.equals(command) || !commands(work).contains(command)
                        || !hard.equals(override.required("hard").textValue())) {
                    throw new IllegalArgumentException("The review choice must change an offered focal action");
                }
                applied[0] = true;
                return command;
            }

            public AgreementRequest chooseAgreement(BotAgreementSeat work, AgreementRequest hard) {
                if (!decision.equals("agreement") || !work.getSeat().getValue().equals("p" + (focal + 1))
                        || hard.getOfferId() == null) return hard;
                var offer = work.getTable().getOffers().stream()
                        .filter(item -> item.getId().equals(hard.getOfferId())).findFirst().orElseThrow();
                if (offer.getSize() == null || !offer.getOperations().contains(AgreementOperation.DECLINE)) {
                    return hard;
                }
                int index = ordinal[0]++;
                var decline = new AgreementRequest(hard.getOperationId(), hard.getExpectedRevision(),
                        AgreementOperation.DECLINE, null, null, null, hard.getOfferId(), null,
                        hard.getExpectedAgreementVersion());
                if (fork && index == override.required("ordinal").intValue()) {
                    if (!override.required("command").asText().equals("DECLINE")
                            || !override.required("hard").asText().equals(hard.getOperation().name())
                            || hard.getOperation() == AgreementOperation.DECLINE) {
                        throw new IllegalArgumentException("The review must choose a different legal reply");
                    }
                    applied[0] = true;
                    return decline;
                }
                if (fork) return hard;
                var candidate = ResearchPair.chooseAgreement(rule, work, hard);
                var position = new LinkedHashMap<String, Object>();
                position.put("ordinal", index);
                position.put("decision", "agreement");
                position.put("hard", hard.getOperation().name());
                position.put("candidate", candidate.getOperation().name());
                position.put("offerSize", offer.getSize().name());
                position.put("returnSize", offer.getReturnSize() == null ? null : offer.getReturnSize().name());
                position.put("mediumFrom", offer.getScale().getMediumFrom());
                position.put("highFrom", offer.getScale().getHighFrom());
                position.put("options", List.of(hard.getOperation().name(), "DECLINE"));
                positions.add(position);
                return hard;
            }
        });
        if (fork && !applied[0]) throw new IllegalArgumentException("The review position was absent");
        if (fork) return terminal(result);
        // Prefer actual changes and eligible near misses, then retain the earliest ordinary choice.
        positions.sort(Comparator.comparingInt(position -> {
            if (!position.get("hard").equals(position.get("candidate"))) return 0;
            if (position.get("cardPrice") != null
                    || ((String) position.get("hard")).startsWith("attack ")) return 1;
            return 2;
        }));
        return Map.of("control", terminal(result), "eligiblePositions", ordinal[0],
                "positions", positions.stream().limit(3).toList());
    }

    public static void main(String[] args) throws Exception {
        var assets = Path.of(args[0]);
        var arenas = new HashMap<Integer, CampaignArena>();
        try (var reader = new BufferedReader(new InputStreamReader(System.in))) {
            for (String line; (line = reader.readLine()) != null; ) {
                var request = CampaignArena.JSON.readTree(line);
                int count = request.required("game").required("count").intValue();
                if (!arenas.containsKey(count)) arenas.put(count, new CampaignArena(count, assets));
                System.out.println(CampaignArena.JSON.writeValueAsString(run(arenas.get(count), request)));
            }
        }
    }
}
