import static com.google.common.truth.Truth.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/** Whole-game regressions on reserved synthetic deals, outside all fitting and qualification. */
public final class StrategyDiagnosticsTest {
    private final CampaignArena arena;
    private final JsonNode model;

    private StrategyDiagnosticsTest() throws Exception {
        arena = new CampaignArena(6, Path.of("web/public/assets/automata"));
        var path = Path.of("scripts/automata_campaign/purchase/purchase-v1.json");
        model = CampaignArena.JSON.readTree(path.toFile());
    }

    private ObjectNode request(int seed, int seat, String purchase) {
        ObjectNode match = CampaignArena.JSON.valueToTree(Map.of(
            "seed", seed, "count", 6, "seat", seat, "adopters", List.of(),
            "map", "standard", "drawThree", false, "deckModification", false,
            "immediateMasterArtDiscard", false, "initialCard", "any", "trace", true));
        match.put("roster", "incumbent");
        match.set("model", model);
        match.putObject("arms").putObject("focal").put("purchase", purchase);
        return match;
    }

    private JsonNode receipt(JsonNode request) throws Exception {
        JsonNode result = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, request));
        return result.required("arms").required("focal");
    }

    private void observationsPreserveHardPlay() throws Exception {
        var request = request(92019, 0, "hard");
        var plain = arena.play(request);
        var observed = receipt(request);
        assertThat(plain).doesNotContainKey("diagnostics");
        assertThat(observed.required("digest").asText()).isEqualTo(plain.get("commandDigest"));
        assertThat(observed.required("discussion").asText()).isEqualTo(plain.get("discussionDigest"));
        assertThat(observed.required("score").intValue()).isEqualTo(plain.get("score"));
    }

    private void turnSevenStopsBeforeLaterRecovery() throws Exception {
        var data = receipt(request(92019, 0, "hard")).required("diagnostics");
        assertThat(data.required("through7").intValue()).isEqualTo(1);
        assertThat(data.required("cardMisery7").intValue()).isEqualTo(15);
        assertThat(data.required("recovered7").intValue()).isEqualTo(6);
        assertThat(data.required("relief7").intValue()).isEqualTo(4);
        assertThat(data.required("humanBody7").intValue()).isEqualTo(1);
        assertThat(data.required("markers7").intValue()).isEqualTo(20);
        assertThat(data.required("relief").intValue()).isEqualTo(17);
        assertThat(data.required("trigger").asText()).isEqualTo("survived");
    }

    private void frozenLearnerOverridesSafeRecommendation() throws Exception {
        var result = receipt(request(92022, 0, "learner"));
        var data = result.required("diagnostics");
        assertThat(result.required("score").isNull()).isTrue();
        assertThat(data.required("trigger").asText()).isEqualTo("advance");
        assertThat(data.required("chaosTurn").intValue()).isEqualTo(10);
        assertThat(data.required("fatalOverride").intValue()).isEqualTo(1);
    }

    private void finalCardPlayHasItsOwnTrigger() throws Exception {
        var data = receipt(request(92021, 4, "learner")).required("diagnostics");
        assertThat(data.required("trigger").asText()).isEqualTo("finalCards");
        assertThat(data.required("chaosTurn").intValue()).isEqualTo(11);
        assertThat(data.required("fatalOverride").intValue()).isEqualTo(0);
        assertThat(data.required("stabilization").intValue()).isEqualTo(2);
    }

    private void retargetingChangesTheRecordedSelfHit() throws Exception {
        var job = request(92020, 0, "hard");
        var arms = (ObjectNode) job.required("arms");
        var model = arms.putObject("retarget").put("purchase", "hard")
            .putObject("policies").putObject("black-death").put("threshold", 0);
        model.putObject("weights").put("ownLoss", -1.).put("rivalMarkers", 1.);

        JsonNode result = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, job));

        var reference = result.at("/arms/focal/diagnostics");
        assertThat(reference.required("blackDeathPlays").intValue()).isEqualTo(2);
        assertThat(reference.required("selfHits").intValue()).isEqualTo(2);
        assertThat(reference.required("avoidableSelfHarm").intValue()).isEqualTo(1);
        var retargeted = result.at("/arms/retarget/diagnostics");
        assertThat(retargeted.required("blackDeathPlays").intValue()).isGreaterThan(0);
        assertThat(retargeted.required("avoidableSelfHarm").intValue()).isEqualTo(0);
    }

    private void leaderModelCanDeferUnfundedPlays() throws Exception {
        var job = request(92020, 0, "hard");
        var arms = (ObjectNode) job.required("arms");
        var model = arms.putObject("defer").put("purchase", "hard")
            .putObject("policies").putObject("leader").put("threshold", 0);
        model.putObject("weights").put("unfundedCredit", -1.);

        JsonNode result = CampaignArena.JSON.valueToTree(StrategyArena.play(arena, job));

        var reference = result.at("/arms/focal/diagnostics");
        assertThat(reference.required("leaderPlays").intValue()).isEqualTo(5);
        assertThat(reference.required("unfundedCredit").intValue()).isEqualTo(3);
        var deferred = result.at("/arms/defer/diagnostics");
        assertThat(deferred.required("leaderPlays").intValue()).isGreaterThan(0);
        assertThat(deferred.required("unfundedCredit").intValue()).isEqualTo(0);
    }

    public static void main(String[] args) throws Exception {
        var tests = new StrategyDiagnosticsTest();
        tests.observationsPreserveHardPlay();
        tests.turnSevenStopsBeforeLaterRecovery();
        tests.frozenLearnerOverridesSafeRecommendation();
        tests.finalCardPlayHasItsOwnTrigger();
        tests.retargetingChangesTheRecordedSelfHit();
        tests.leaderModelCanDeferUnfundedPlays();
    }
}
