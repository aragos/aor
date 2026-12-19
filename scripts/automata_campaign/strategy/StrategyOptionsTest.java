import static com.google.common.truth.Truth.assertThat;
import static com.google.common.truth.Truth.assertWithMessage;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import dev.aragos.aor.ActivityPlanPreview;
import dev.aragos.aor.EventId;
import dev.aragos.aor.MiseryStep;
import dev.aragos.aor.PlannedAction;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

/** Check projections, controls and command replay in whole games with real acting-seat views. */
public final class StrategyOptionsTest implements CampaignArena.PurchaseController {
    private final Map<String, Integer> samples = new HashMap<>();
    private int depthThree;
    private int unlocked;
    private int controls;

    private String check(String family, ReleasedHard.Decision work, String hard) {
        var slate = StrategyOptions.options(family, work, hard, Set.of());
        assertThat(slate.getFirst().command()).isEqualTo(hard);
        assertThat(slate.size() > 1).isEqualTo(StrategyOptions.eligible(family, work, hard));
        if (slate.size() == 1) return hard;
        var legal = work.observation().getCandidates().stream()
            .map(c -> c.getCommand()).collect(Collectors.toSet());
        for (var option : slate) {
            var command = option.command();
            var f = option.features();
            assertWithMessage("Duplicate or illegal command %s", command).that(legal.remove(command)).isTrue();
            assertThat(f.values().stream().allMatch(Double::isFinite)).isTrue();
            switch (family) {
                case "bid" -> assertThat(f.get("amount")).isEqualTo(Double.parseDouble(command.split(" ")[1]));
                case "expansion" -> assertThat(f.get("attack")).isEqualTo(command.startsWith("attack ") ? 1. : 0.);
                case "commodity" -> assertThat(f.get("sell")).isEqualTo(command.equals("pass") ? 0. : 1.);
                case "names" -> assertThat(f).containsExactly("name." + command.replace("buy-advance ", ""), 1.);
                case "purchase" -> {
                    assertThat(f.get("survival.headroom")).isAtLeast(0.);
                    assertThat(f.get("survival.headroom")).isAtMost((double) MiseryStep.CHAOS.ordinal());
                    if (!command.equals(hard)) assertThat(StrategyPurchase.safe(work.view(), command)).isTrue();
                }
            }
        }
        if (samples.merge(family, 1, Integer::sum) > 1) return hard;
        var other = slate.getLast();
        assertThat(StrategyOptions.options(family, work, other.command(), Set.of()).getFirst())
            .isEqualTo(other);
        return other.command();
    }

    @Override
    public String choose(int seat, ReleasedHard.Decision work, String hard) {
        return switch (work.observation().getDecision()) {
            case "buy-tokens" -> check("bid", work, hard);
            case "expand" -> check("expansion", work, hard);
            case "play-cards" -> check("commodity", work, hard);
            default -> hard;
        };
    }

    @Override
    public String purchase(ReleasedHard.Decision work, String hard, int seed,
                           Function<List<PlannedAction>, ActivityPlanPreview> preview) {
        check("purchase", work, hard);
        String alternative = check("names", work, hard);
        if (!StrategyOptions.eligible("names", work, hard)) return hard;
        var discards = Set.of(EventId.FAMINE.getCardId(), EventId.MYSTICISM_ABOUNDS.getCardId(),
            EventId.RELIGIOUS_STRIFE.getCardId(), EventId.REVOLUTIONARY_UPRISINGS.getCardId());
        for (var option : StrategyPurchase.options(work, hard, discards)) {
            assertThat(option.features().get("survival.eventSpaces")).isEqualTo(0.);
        }
        var root = work.observation().getCandidates().stream()
            .map(c -> c.getCommand()).collect(Collectors.toSet());
        var full = PurchasePlanner.project(work, hard, preview);
        var shorter = PurchasePlanner.project(work, hard, preview, PurchasePlanner.Search.TWO_PURCHASES);
        var locked = PurchasePlanner.project(work, hard, preview, PurchasePlanner.Search.ROOT_OFFERS_ONLY);
        var firstTwo = full.nodes().stream().filter(n -> n.parent() < 0
            || full.nodes().get(n.parent()).parent() < 0).toList();
        assertThat(firstTwo).isEqualTo(shorter.nodes());
        depthThree += full.nodes().size() - firstTwo.size();
        assertThat(locked.nodes().stream().allMatch(n -> root.contains(n.option().command()))).isTrue();
        unlocked += full.nodes().stream().filter(n -> !root.contains(n.option().command())).count();
        var baskets = StrategyOptions.baskets(full, work.observation().getAvailableCash(),
            work.view().getHand().size());
        assertThat(baskets.nodes()).hasSize(full.nodes().size());
        for (var basket : baskets.nodes()) {
            assertThat(basket.parent()).isEqualTo(-1);
            assertThat(root).contains(basket.option().command());
            assertThat(basket.option().features().keySet()).containsNoneOf("followups", "unlocked", "savings");
        }
        if (!alternative.equals(hard)) return alternative;
        var arms = List.of("short", "locked", "basket");
        var model = new PurchasePilot.Model(Map.of("discount", 1.0, "misery", -1.0), 0);
        var choice = StrategyOptions.purchase(arms.get(controls++ % arms.size()), work, hard, preview, model);
        assertThat(choice.nodes()).isAtMost(64);
        assertThat(root).contains(choice.command());
        return choice.command();
    }

    private static void recoveryUsesPerSpaceRounding() {
        var relief = StrategyPurchase.recover(MiseryStep.HUNDRED_FIFTY, 2, 15, 10, true);
        assertThat(relief).isEqualTo(new StrategyPurchase.Recovery(MiseryStep.HUNDRED_TWENTY_FIVE, 12));
    }

    private static void reliefCannotUndoChaos() {
        var relief = StrategyPurchase.recover(MiseryStep.CHAOS, 3, 1000, 60, true);
        assertThat(relief).isEqualTo(new StrategyPurchase.Recovery(MiseryStep.CHAOS, 1000));
    }

    private static void indulgenceScalesWithActiveRivals() {
        for (int rivals = 2; rivals <= 5; rivals++) {
            var owner = StrategyPurchase.opening(1, 1, 2, rivals, true);
            var debtor = StrategyPurchase.opening(1, 1, 2, rivals, false);
            int swing = owner.tokenChange() + owner.cashChange() - debtor.tokenChange() - debtor.cashChange();
            assertThat(swing).isEqualTo(2 * rivals);
            assertThat(debtor).isEqualTo(new StrategyPurchase.Opening(-1, -3));
        }
    }

    private static ObjectNode sixSeatRequest() throws Exception {
        ObjectNode request = CampaignArena.JSON.valueToTree(Map.of(
            "seed", 92022, "count", 6, "seat", 0, "adopters", List.of(), "roster", "incumbent",
            "map", "standard", "drawThree", false, "deckModification", false,
            "initialCard", "any", "immediateMasterArtDiscard", false));
        var path = Path.of("scripts/automata_campaign/purchase/purchase-v1.json");
        request.set("model", CampaignArena.JSON.readTree(path.toFile()));
        return request;
    }

    private static void guardStopsKnownFatalOverride(CampaignArena arena) throws Exception {
        var request = sixSeatRequest();
        var variants = request.putObject("arms");
        for (var policy : List.of("learner", "guarded", "adaptive", "combined")) {
            variants.putObject(policy).put("purchase", policy);
        }
        JsonNode receipt = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, request));
        var arms = receipt.required("arms");
        assertThat(arms.at("/learner/diagnostics/fatalOverride").asInt()).isEqualTo(1);
        for (String policy : List.of("guarded", "adaptive")) {
            var flag = arms.required(policy).required("diagnostics").required("fatalOverride");
            assertThat(flag.intValue()).isEqualTo(0);
        }
        int adaptive = arms.at("/adaptive/nodes").asInt();
        assertThat(adaptive).isGreaterThan(0);
        assertThat(adaptive).isLessThan(arms.at("/combined/nodes").asInt());
    }

    private static void probeDanger(CampaignArena arena) throws Exception {
        var request = sixSeatRequest();
        request.putObject("arms").putObject("base").put("purchase", "guarded");
        request.putObject("sample").put("family", "purchase").put("focus", "danger")
            .put("salt", 11).put("skip", 0);
        JsonNode result = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, request));
        var sample = result.required("sample");
        assertThat(sample.required("command").asText()).isEqualTo("buy-advance B");
        assertThat(sample.at("/baseline/survival.headroom").doubleValue()).isEqualTo(6.);
        assertThat(sample.at("/alternative/survival.headroom").doubleValue()).isEqualTo(5.);
    }

    private static void probeLearnedTrajectory(CampaignArena arena) throws Exception {
        var request = sixSeatRequest();
        var arms = request.putObject("arms");
        var model = arms.putObject("base").put("purchase", "hard").putObject("policies")
            .putObject("purchase").put("threshold", 0);
        model.putObject("weights").put("survival.headroom", 1.0);
        JsonNode original = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, request));
        var base = original.at("/arms/base");
        assertThat(base.required("switches").intValue()).isGreaterThan(0);
        var probe = request.putObject("sample").put("family", "purchase").put("salt", 11).put("skip", 0);
        for (var focus : List.of("ordinary", "late", "economy", "danger")) {
            probe.put("focus", focus);
            JsonNode result = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, request));
            assertThat(result.at("/arms/base/digest")).isEqualTo(base.required("digest"));
            var sample = result.required("sample");
            if (focus.equals("danger")) {
                assertThat(sample.isNull()).isTrue();
            } else {
                assertThat(sample.required("baseline").has("survival.headroom")).isTrue();
                assertThat(sample.required("alternative").has("economy.ownerShare")).isTrue();
            }
        }
    }

    public static void main(String[] args) throws Exception {
        recoveryUsesPerSpaceRounding();
        reliefCannotUndoChaos();
        indulgenceScalesWithActiveRivals();
        var six = new CampaignArena(6, Path.of("web/public/assets/automata"));
        guardStopsKnownFatalOverride(six);
        probeDanger(six);
        probeLearnedTrajectory(six);
        var arena = new CampaignArena(4, Path.of("web/public/assets/automata"));
        var test = new StrategyOptionsTest();
        for (int i = 0; i < 4; i++) {
            var request = CampaignArena.JSON.valueToTree(Map.of(
                "seed", 58100 + i, "count", 4, "seat", i, "adopters", List.of(),
                "map", i % 2 == 0 ? "standard" : "european", "drawThree", i >= 2,
                "deckModification", i >= 2, "immediateMasterArtDiscard", i % 3 == 0,
                "initialCard", i == 1 ? "commodity-only" : "any", "trace", true));
            arena.play(request, test);
        }
        assertThat(test.samples).hasSize(5);
        assertThat(test.controls).isAtLeast(3);
        assertThat(test.unlocked).isGreaterThan(0);
        assertThat(test.depthThree).isGreaterThan(0);
        System.out.printf("options=%s newlyOffered=%d depth3=%d%n", test.samples, test.unlocked, test.depthThree);
    }
}
