import com.fasterxml.jackson.databind.JsonNode;

import dev.aragos.aor.*;
import dev.aragos.aor.ai.BotModelKt;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;

/** Query the compiled production creation selector and effective-state policy gate. */
public final class ProductionProbe {
    public static void main(String[] args) throws Exception {
        Class<?> gate;
        try {
            gate = Class.forName("dev.aragos.aor.MarketBidQualification");
        } catch (ClassNotFoundException e) {
            gate = null;
        }
        Object instance = gate == null ? null : gate.getField("INSTANCE").get(null);
        var reader = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = reader.readLine()) != null; ) {
            JsonNode s = CampaignArena.JSON.readTree(line);
            int count = s.required("count").asInt();
            var opts =
                    new RuleOptions(
                            s.get("deckModification").asBoolean(),
                            Arrays.stream(InitialCardRule.values())
                                    .filter(
                                            v ->
                                                    v.getCommandValue()
                                                            .equals(s.get("initialCard").asText()))
                                    .findFirst()
                                    .orElseThrow(),
                            s.get("immediateMasterArtDiscard").asBoolean(),
                            MapRule.valueOf(
                                    s.get("map").asText().toUpperCase(java.util.Locale.ROOT)),
                            s.get("drawThree").asBoolean());
            var players =
                    IntStream.rangeClosed(1, count)
                            .mapToObj(i -> new Player(new PlayerId("p" + i), "Seat " + i))
                            .toList();
            var header =
                    new GameHeader(
                            players,
                            players.getFirst().getId(),
                            GameKt.RULES_VERSION,
                            GameKt.DATA_VERSION,
                            1,
                            1,
                            1,
                            true);
            var state = TextCodecKt.replay(header, List.of());
            for (var option : opts.configurationCommands())
                state = state.step(new Entry.Action(header.getCreatorId(), option));
            if (!state.getRules().equals(opts))
                throw new IllegalStateException("Effective setup mismatch");
            String version =
                    gate == null
                            ? BotModelKt.hardAutomataVersion(count)
                            : (String)
                                    gate.getMethod(
                                                    "controllerVersion",
                                                    int.class,
                                                    RuleOptions.class)
                                            .invoke(instance, count, opts);
            boolean enabled =
                    gate != null
                            && (Boolean)
                                    gate.getMethod("includes", GameState.class)
                                            .invoke(instance, state);
            var model = ReleasedHard.model(count);
            if (enabled != version.equals("aor-hard-2026-12-07-1")
                    || (!enabled && !(ReleasedHard.hasSurplusPolicy() && ReleasedHard.surplusScope(count, opts) ? ReleasedHard.SURPLUS_VERSION : model.version()).equals(version)))
                throw new IllegalStateException("This release requires a new current Hard adapter");
            System.out.println(
                    CampaignArena.JSON.writeValueAsString(
                            Map.of(
                                    "setup",
                                    s,
                                    "version",
                                    version,
                                    "market",
                                    enabled,
                                    "asset",
                                    model.digest(),
                                    "path",
                                    model.path())));
        }
    }
}
