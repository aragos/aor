import dev.aragos.aor.GameHeader;
import dev.aragos.aor.GameKt;
import dev.aragos.aor.JsonKt;
import dev.aragos.aor.Player;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.TextCodecKt;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Map;
import java.util.stream.IntStream;

/** Restore an already recorded position. Every chance result is supplied by the canonical history. */
class ReplayWindow {
    public static void main(String[] args) throws Exception {
        var players = IntStream.rangeClosed(1, 4)
            .mapToObj(i -> new Player(new PlayerId("p" + i), "Seat " + i)).toList();
        var header = new GameHeader(players, players.getFirst().getId(),
            GameKt.RULES_VERSION, GameKt.DATA_VERSION, 1, 1, 1);
        var mapper = JsonKt.getJson();
        var reader = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = reader.readLine()) != null;) {
            var req = mapper.readTree(line);
            var state = TextCodecKt.replay(header, java.util.List.of());
            for (var entry : req.required("entries")) {
                state = state.step(dev.aragos.aor.TextCodec.INSTANCE.parse(entry.asText()));
            }
            var seat = players.get(req.required("seat").asInt()).getId();
            var self = state.playerState(seat);
            var order = state.getTurnOrder();
            System.out.println(mapper.writeValueAsString(Map.of(
                "cash", self.getCash(), "stock", self.getStockTokens(), "pool", self.getPoolTokens(),
                "box", state.getOrderBoxes().getOrDefault(seat, 0), "rank", order.indexOf(seat) + 1,
                "order", order.stream().map(PlayerId::getValue).toList(), "stage", state.getStage().name())));
        }
    }
}
