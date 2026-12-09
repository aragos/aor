import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import dev.aragos.aor.CardCommand;
import dev.aragos.aor.Entry;
import dev.aragos.aor.GameHeader;
import dev.aragos.aor.GameState;
import dev.aragos.aor.Player;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.TextCodec;
import dev.aragos.aor.TurnCommand;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.stream.Collectors;

/** Replay private histories locally. Export decision quotes and same-turn outcomes without identities. */
class PatronageCases {
    record BuyerTurn(PlayerId buyer, Integer turn) {}
    record Claim(BuyerTurn buyer, int entry, int seats, int fee, Set<Character> discounts,
                 Map<Character, Integer> affordableSavings) {}
    record Purchase(int entry, char advance) {}

    public static void main(String[] args) throws Exception {
        var json = new ObjectMapper();
        var cases = new ArrayList<Map<String, Object>>();
        for (var game : json.readTree(Path.of(args[0]).toFile()).required("games")) {
            var header = game.required("header");
            var participants = header.required("players");
            int bots = 0;
            var players = new ArrayList<Player>();
            for (var seat : participants) {
                if (seat.required("name").asText().matches("Automated [0-9]+")) bots++;
                var id = new PlayerId(seat.required("id").asText());
                players.add(new Player(id, id.getValue()));
            }
            if (bots == players.size() - 1) cases.addAll(replay(game, header, players));
        }
        System.out.println(json.writeValueAsString(cases));
    }

    static List<Map<String, Object>> replay(JsonNode game, JsonNode h, List<Player> players) {
        var header = new GameHeader(players, new PlayerId(h.required("creatorId").asText()),
                h.required("rulesVersion").asText(), h.required("dataVersion").asText(),
                h.path("drawRenaissanceFromTurn").asInt(1), option(h, "darkCaravanFromTurn"),
                option(h, "automaticChaosOrderFromTurn"));
        var state = dev.aragos.aor.TextCodecKt.replay(header, List.of());
        var claims = new ArrayList<Claim>();
        var purchases = new HashMap<BuyerTurn, List<Purchase>>();
        int index = 0;
        for (var line : game.required("entries")) {
            var entry = TextCodec.INSTANCE.parse(line.asText());
            var next = state.step(entry);
            if (entry instanceof Entry.Action action) {
                var buyer = new BuyerTurn(action.getActor(), state.getTurnNumber());
                if (action.getCommand() instanceof CardCommand.PatronizeLeader claim) {
                    var quote = claim(state, next, action, claim, buyer, index);
                    if (quote != null) claims.add(quote);
                } else if (action.getCommand() instanceof TurnCommand.BuyAdvance purchase) {
                    purchases.computeIfAbsent(buyer, ignored -> new ArrayList<>())
                            .add(new Purchase(index, purchase.getLetter()));
                }
            }
            state = next;
            index++;
        }
        return claims.stream().map(claim -> Map.<String, Object>of(
                "count", claim.seats(), "fee", claim.fee(), "affordableNextAdvanceSavings", claim.affordableSavings(),
                "boughtMatchingDiscountSameTurn", purchases.getOrDefault(claim.buyer(), List.of()).stream()
                        .anyMatch(p -> p.entry() > claim.entry() && claim.discounts().contains(p.advance())))).toList();
    }

    static Integer option(JsonNode node, String key) {
        return node.path(key).canConvertToInt() ? node.path(key).intValue() : null;
    }

    static Claim claim(GameState state, GameState next, Entry.Action action, CardCommand.PatronizeLeader command,
                       BuyerTurn buyer, int index) {
        var before = state.viewForDecision(action.getActor());
        var offer = before.getPatronageOffers().stream().filter(o -> o.getCommand().equals(command.toText()))
                .findFirst().orElseThrow();
        if (offer.getCost() == 0) return null;
        var discounts = before.getPlayedLeaderDiscounts().stream().filter(l -> l.getLeader().equals(command.getLeader()))
                .flatMap(l -> l.getDiscounts().stream()).filter(d -> d.getEffectiveDiscount() > 0)
                .map(d -> d.getAdvance().getLetter()).collect(Collectors.toSet());
        var prices = new HashMap<Character, Integer>();
        before.getAdvanceOffers().forEach(o -> prices.put(o.getAdvance().getLetter(), o.getPrice()));
        var savings = new TreeMap<Character, Integer>();
        for (var option : next.viewForDecision(action.getActor()).getAdvanceOffers()) {
            var advance = option.getAdvance().getLetter();
            var price = prices.get(advance);
            if (option.getUnavailableReason() == null && price != null && option.getPrice() != null
                    && price > option.getPrice()) savings.put(advance, price - option.getPrice());
        }
        return new Claim(buyer, index, state.getHeader().getPlayers().size(), offer.getCost(), discounts, savings);
    }
}
