import static com.google.common.truth.Truth.assertThat;

import dev.aragos.aor.CardBoardLossView;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.ProvinceId;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Regression games use existing option-test seeds and the released six-player selector. */
public final class StrategyEventsTest {
    private static final PlayerId FIRST = new PlayerId("p1");
    private static final PlayerId SECOND = new PlayerId("p2");
    private static final StrategyEvents.Loss MARKER = new StrategyEvents.Loss(1, 0);

    private static void neutralDefendersDoNotCountAsActiveVictims() {
        var actor = new PlayerId("p3");
        var losses = List.of(
            new CardBoardLossView(new ProvinceId("rome"), FIRST, true, 0),
            new CardBoardLossView(new ProvinceId("florence"), SECOND, false, 1));
        var area = StrategyEvents.Area.from(losses, actor, Set.of(FIRST));
        assertThat(area.rivals()).containsExactly(FIRST, MARKER);
    }

    private static void cannotSubstituteAnotherVictim() {
        var original = new StrategyEvents.Area(MARKER, Map.of(FIRST, MARKER));
        var safer = new StrategyEvents.Area(StrategyEvents.Loss.NONE,
            Map.of(SECOND, new StrategyEvents.Loss(3, 0)));
        assertThat(safer.saferThan(original)).isFalse();
    }

    private static void cannotTradeOwnMarkersForSquares() {
        var original = new StrategyEvents.Area(MARKER, Map.of());
        var alternative = new StrategyEvents.Area(new StrategyEvents.Loss(0, 1), Map.of());
        assertThat(alternative.saferThan(original)).isFalse();
    }

    private static void cannotTradeRivalSquaresForMarkers() {
        var original = new StrategyEvents.Area(MARKER, Map.of(FIRST, new StrategyEvents.Loss(0, 1)));
        var alternative = new StrategyEvents.Area(StrategyEvents.Loss.NONE, Map.of(FIRST, MARKER));
        assertThat(alternative.saferThan(original)).isFalse();
    }

    private static void requiresStrictImprovementForActor() {
        var original = new StrategyEvents.Area(MARKER, Map.of());
        var alternative = new StrategyEvents.Area(MARKER, Map.of(SECOND, MARKER));
        assertThat(alternative.saferThan(original)).isFalse();
    }

    private static void canSaveSquaresWithoutSavingAMarker() {
        var original = new StrategyEvents.Area(new StrategyEvents.Loss(1, 1), Map.of(FIRST, MARKER));
        var alternative = new StrategyEvents.Area(MARKER, Map.of(FIRST, MARKER, SECOND, MARKER));
        assertThat(alternative.saferThan(original)).isTrue();
    }

    private static List<PurchaseOptions.Option> offers(CampaignArena arena, int seed, int seat,
                                                       String selected) throws Exception {
        var request = CampaignArena.JSON.valueToTree(Map.of(
            "seed", seed, "count", 6, "seat", seat, "adopters", List.of(), "roster", "incumbent",
            "map", "standard", "drawThree", false, "deckModification", false,
            "initialCard", "any", "immediateMasterArtDiscard", false));
        var captured = new ArrayList<PurchaseOptions.Option>();
        arena.play(request, (actor, work, hard) -> {
            if (actor != seat || !hard.equals(selected)) return hard;
            var slate = StrategyOptions.options("black-death", work, hard, Set.of());
            captured.addAll(slate);
            return new PurchasePilot.Model(Map.of("ownLoss", -1., "rivalMarkers", 1.), 0).choose(slate);
        });
        return List.copyOf(captured);
    }

    private static void ordinaryPlayCanRetargetOrPass(CampaignArena arena) throws Exception {
        String hard = "play hand-37 area i";
        var slate = offers(arena, 92020, 0, hard);
        assertThat(slate).hasSize(9);
        assertThat(slate.getFirst().command()).isEqualTo(hard);
        assertThat(slate.getFirst().features()).containsAtLeast(
            "ownMarkers", 3., "ownTokens", 4., "avoidableSelfHarm", 1., "reserveSaved", 1.);
        var other = slate.stream().filter(o -> o.command().equals("play hand-37 area vii"))
            .findFirst().orElseThrow();
        assertThat(other.features()).containsAtLeast("ownLoss", 0., "rivalMarkers", 13.,
            "leaderMarkers", 5., "leaderTokens", 0., "avoidableSelfHarm", 0.);
        assertThat(slate).contains(new PurchaseOptions.Option("pass", Map.of("play", 0.), 0));
    }

    private static void mandatoryFinalPlayCannotPassOrSaveStabilization(CampaignArena arena)
            throws Exception {
        var slate = offers(arena, 92018, 2, "play hand-84 area i");
        assertThat(slate).hasSize(8);
        for (var option : slate) {
            assertThat(option.command()).startsWith("play hand-84 area ");
            assertThat(option.features()).containsEntry("reserveSaved", 0.);
        }
        assertThat(slate.getFirst().features()).containsEntry("finalMargin", -2.);
    }

    public static void main(String[] args) throws Exception {
        neutralDefendersDoNotCountAsActiveVictims();
        cannotSubstituteAnotherVictim();
        cannotTradeOwnMarkersForSquares();
        cannotTradeRivalSquaresForMarkers();
        requiresStrictImprovementForActor();
        canSaveSquaresWithoutSavingAMarker();
        var arena = new CampaignArena(6, Path.of("web/public/assets/automata"));
        ordinaryPlayCanRetargetOrPass(arena);
        mandatoryFinalPlayCannotPassOrSaveStabilization(arena);
    }
}
