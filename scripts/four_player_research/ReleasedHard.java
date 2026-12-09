import com.fasterxml.jackson.databind.JsonNode;
import dev.aragos.aor.FinalAdvanceOffer;
import dev.aragos.aor.FinalAdvancePlan;
import dev.aragos.aor.GameState;
import dev.aragos.aor.GameView;
import dev.aragos.aor.JsonKt;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.Prompt;
import dev.aragos.aor.ai.BotModels;
import dev.aragos.aor.ai.BotObservation;
import dev.aragos.aor.ai.BotObservations;
import dev.aragos.aor.ai.CheckpointPolicy;
import dev.aragos.aor.ai.MarketProfile;
import dev.aragos.aor.ai.PhaseInitiativeInput;
import dev.aragos.aor.ai.PhaseInitiativePolicy;
import dev.aragos.aor.ai.QualifiedHardPolicy;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.Map;

/** Four-player aor-hard-2026-12-02-1, with the same projections and reply mapping as the browser. */
public final class ReleasedHard {
    public static final String VERSION = "aor-hard-2026-12-02-1";
    public static final String DIGEST = "12b7cef88c5e98b7b55c7feb0d306f69070b8864f52d8c717166329b1778ed2e";
    private final CheckpointPolicy policy;

    public ReleasedHard(Path model) throws Exception {
        byte[] bytes = Files.readAllBytes(model);
        String actual = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        if (!DIGEST.equals(actual)) throw new IllegalArgumentException("Unexpected four-player Hard model digest " + actual);
        JsonNode data = JsonKt.getJson().readTree(bytes);
        var weights = new LinkedHashMap<String, Double>();
        data.required("weights").properties().forEach(e -> weights.put(e.getKey(), e.getValue().doubleValue()));
        var expansion = new ArrayList<Double>();
        var profile = data.required("marketProfile");
        profile.required("expansion").forEach(weight -> expansion.add(weight.doubleValue()));
        var tuning = new MarketProfile(profile.required("markerScale").doubleValue(),
            profile.required("commodityScale").doubleValue(), profile.required("earlyShift").doubleValue(), expansion);
        policy = new CheckpointPolicy(BotModels.INSTANCE.fromSerializedWeights(weights,
            data.required("schemaVersion").intValue()), 4, true, tuning, data.required("lateTokenFloor").booleanValue());
    }

    public record Decision(GameView view, BotObservation observation, PhaseInitiativeInput initiative,
                           FinalAdvanceOffer finish, Map<String, String> responses, String command) {}

    public Decision decide(GameState state, PlayerId actor, int seed) {
        var prompt = state.prompts().getFirst();
        String choice = switch (prompt) {
            case Prompt.SinglePlayer p -> p.getChoice();
            case Prompt.MultiPlayer p -> p.getChoice();
            default -> throw new IllegalArgumentException("Authority prompts cannot be sent to a policy.");
        };
        GameView view = state.viewForDecision(actor);
        var observation = BotObservations.INSTANCE.from(view, state.legalChoices(actor), actor, choice,
            state.getHeader().getRulesVersion());
        if (choice.equals("purchase-advances")) observation = QualifiedHardPolicy.INSTANCE.patronage(observation, view);
        Map<String, String> responses = choice.equals("expand")
            ? QualifiedHardPolicy.INSTANCE.attackResponses(observation, view) : Map.of();
        var initiative = choice.equals("buy-tokens") ? PhaseInitiativePolicy.INSTANCE.project(view, actor, true) : null;
        var finish = choice.equals("purchase-advances") ? FinalAdvancePlan.Companion.quote(state, view, actor) : null;
        String command = policy.choose(observation, initiative, finish, seed);
        return new Decision(view, observation, initiative, finish, responses, responses.getOrDefault(command, command));
    }
}
