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

/** Pre-qualification saved Hard selectors and their immutable, count-specific assets. */
public final class ReleasedHard {
    public record Model(String version, String path, String digest) {}
    public static Model model(int count) {
        return switch (count) {
            case 3 -> new Model("aor-hard-2026-12-02-1", "aor-hard-2026-11-22-2/three-player-model.json",
                "353af76e3c9207ca7a93297189d3ea9d4be5c6e547cce657ef07215e3c9bb821");
            case 4 -> new Model("aor-hard-2026-12-02-1", "aor-hard-2026-11-30-1/four-player-model.json",
                "12b7cef88c5e98b7b55c7feb0d306f69070b8864f52d8c717166329b1778ed2e");
            case 5 -> new Model("aor-hard-2026-11-30-1", "aor-hard-2026-11-30-1/five-player-model.json",
                "0e69700e94e04036eddef447bb4b309ad8cdecdf085c89c1a5796afe004cb73e");
            case 6 -> new Model("aor-hard-2026-12-01-1", "aor-hard-2026-12-01-1/six-player-model.json",
                "c8cc0e77b70105d3e2c5fc892e6fcfd1692cda48c6dadbc6e0f389b596d49c64");
            default -> throw new IllegalArgumentException("Hard supports three through six seats.");
        };
    }
    public static final String SURPLUS_VERSION = "aor-hard-2026-12-11-1";

    /** The audit also runs against frozen distributions predating the card policy. */
    public static boolean hasSurplusPolicy() {
        return ReleasedHard.class.getResource("/dev/aragos/aor/CardSurplusQualification.class") != null;
    }

    public static boolean surplusScope(int count, dev.aragos.aor.RuleOptions rules) {
        return count == 6 && rules.getMap() == dev.aragos.aor.MapRule.EUROPEAN
            && rules.getInitialCard() == dev.aragos.aor.InitialCardRule.ANY
            && !rules.getDrawThreeKeepTwo() && !rules.getDeckModification()
            && !rules.getImmediateMasterArtDiscard();
    }

    /** Independent projection of trial 62's frozen response for differential checks. */
    public static Map<String, String> surplusResponses(Decision work) {
        var obs = work.observation();
        var view = work.view();
        var price = view.getCardPurchaseOffer();
        if (obs.getDecision().equals("buy-card") && price != null
                && obs.getCandidates().stream().anyMatch(c -> c.getCommand().equals("buy-card"))
                && obs.getAvailableCash() - price.getCost() >= view.getStabilizationCost() + 30)
            return Map.of("pass", "buy-card");
        return Map.of();
    }

    private final CheckpointPolicy policy;
    private final int count;

    public ReleasedHard(int count, Path assets) throws Exception {
        this.count = count;
        var model = model(count);
        byte[] bytes = Files.readAllBytes(assets.resolve(model.path()));
        String actual = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        if (!model.digest().equals(actual)) throw new IllegalArgumentException("Unexpected Hard model digest " + actual);
        JsonNode data = JsonKt.getJson().readTree(bytes);
        var weights = new LinkedHashMap<String, Double>();
        data.required("weights").properties().forEach(e -> weights.put(e.getKey(), e.getValue().doubleValue()));
        var profile = data.path("marketProfile");
        var expansion = new ArrayList<Double>();
        profile.path("expansion").forEach(weight -> expansion.add(weight.doubleValue()));
        var tuning = profile.isMissingNode() || profile.isNull() ? new MarketProfile() :
            new MarketProfile(profile.required("markerScale").doubleValue(), profile.required("commodityScale").doubleValue(),
                profile.required("earlyShift").doubleValue(), expansion);
        policy = new CheckpointPolicy(BotModels.INSTANCE.fromSerializedWeights(weights,
            data.required("schemaVersion").intValue()), count, true, tuning, data.path("lateTokenFloor").asBoolean(false));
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
        if (count == 3 && choice.equals("buy-tokens")) observation = QualifiedHardPolicy.INSTANCE.genoaOpening(observation, view);
        if (count == 4 && choice.equals("purchase-advances")) observation = QualifiedHardPolicy.INSTANCE.patronage(observation, view);
        Map<String, String> responses = count == 4 && choice.equals("expand")
            ? QualifiedHardPolicy.INSTANCE.attackResponses(observation, view) : Map.of();
        var initiative = choice.equals("buy-tokens") ? PhaseInitiativePolicy.INSTANCE.project(view, actor, true) : null;
        var finish = choice.equals("purchase-advances") ? FinalAdvancePlan.Companion.quote(state, view, actor) : null;
        String command = policy.choose(observation, initiative, finish, seed);
        return new Decision(view, observation, initiative, finish, responses, responses.getOrDefault(command, command));
    }
}
