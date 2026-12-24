import dev.aragos.aor.AdvanceId;
import dev.aragos.aor.Entry;
import dev.aragos.aor.GameState;
import dev.aragos.aor.GameTransition;
import dev.aragos.aor.GameView;
import dev.aragos.aor.MiseryStep;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.Stage;
import dev.aragos.aor.TurnCommand;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Referee-only observations for one focal player. Nothing here is available to a controller.
 * Track spaces moved, including the last space into Chaos, independently of printed score values.
 * Retain only totals and a fixed-turn snapshot, never actions, cards or private game states.
 */
final class StrategyDiagnostics {
    private enum Cause {
        CARDS("cards"), FINAL_CARDS("finalCards"), ADVANCE("advance"),
        STABILIZATION("stabilization"), RELIEF("relief"), OTHER("other"), SURVIVED("survived");

        final String label;
        Cause(String label) { this.label = label; }
    }

    private final PlayerId focal;
    private final Map<String, Object> metrics = new LinkedHashMap<>();
    private int blackDeathPlays;
    private int selfHits;
    private int avoidableSelfHarm;
    private int leaderPlays;
    private int unfundedCredit;
    private int protectedLeaders;
    private int protectionPaid;
    private int cardMisery;
    private int recovered;
    private int relief;
    private int stabilization;
    private int chaosTurn;
    private Cause trigger = Cause.SURVIVED;
    private boolean replacedSafeRecommendation;

    StrategyDiagnostics(PlayerId focal) {
        this.focal = focal;
    }

    /** Count the selected play, including compelled plays, even when no model was active. */
    void card(ReleasedHard.Decision work, String selected) {
        var family = StrategyOptions.cardFamily(work, selected);
        if (!"leader".equals(family) && !"black-death".equals(family)) return;
        var features = StrategyOptions.cards(family, work, selected).getFirst().features();
        if (family.equals("black-death")) {
            blackDeathPlays++;
            if (features.get("ownMarkers") > 0 || features.get("ownTokens") > 0) selfHits++;
            avoidableSelfHarm += features.get("avoidableSelfHarm").intValue();
        } else {
            leaderPlays++;
            unfundedCredit += features.getOrDefault("unfundedCredit", 0.).intValue();
            int paid = features.get("protection").intValue();
            if (paid > 0) protectedLeaders++;
            protectionPaid += paid;
        }
    }

    /** Quote Hard before applying the chosen move. Only a real terminal transition counts. */
    void purchase(GameView view, String hard, String selected) {
        replacedSafeRecommendation = !hard.equals(selected) && StrategyPurchase.safe(view, hard);
    }

    void observe(GameState before, Entry entry, GameTransition transition) {
        if (before.getTurnNumber() == null || chaosTurn != 0) return;
        int turn = before.getTurnNumber();
        var next = transition.getState();
        var start = before.playerState(focal).getMisery();
        var applied = transition.getApplied().playerState(focal).getMisery();
        var end = next.playerState(focal).getMisery();
        // The last purchase may also trigger an automatic Holy Indulgence debt. Keep its
        // effect separate even if it exactly offsets relief just paid for by the same seat.
        if (start != applied) movement(turn, directCause(before.getStage(), entry), start, applied);
        if (applied != end) movement(turn, Cause.OTHER, applied, end);
        if (turn <= 7 && (next.getTurnNumber() > 7 || next.getStage() == Stage.FINISHED
                || chaosTurn != 0)) {
            snapshot(next, turn == 7 && chaosTurn == 0);
        }
    }

    private Cause directCause(Stage stage, Entry entry) {
        if (stage == Stage.PLAY_CARDS) return Cause.CARDS;
        if (stage == Stage.FINAL_CARD_PLAY) return Cause.FINAL_CARDS;
        if (entry instanceof Entry.Action action && action.getActor().equals(focal)) {
            return switch (action.getCommand()) {
                case TurnCommand.BuyAdvance ignored -> Cause.ADVANCE;
                case TurnCommand.Stabilize ignored -> Cause.STABILIZATION;
                case TurnCommand.RelieveMisery ignored -> Cause.RELIEF;
                default -> Cause.OTHER;
            };
        }
        return Cause.OTHER;
    }

    private void movement(int turn, Cause cause, MiseryStep from, MiseryStep to) {
        int steps = to.ordinal() - from.ordinal();
        if (steps < 0) {
            recovered -= steps;
            if (cause == Cause.RELIEF) relief -= steps;
        } else if (cause == Cause.CARDS || cause == Cause.FINAL_CARDS) {
            cardMisery += steps;
        } else if (cause == Cause.STABILIZATION) {
            stabilization += steps;
        }
        if (to == MiseryStep.CHAOS) {
            chaosTurn = turn;
            trigger = cause;
        }
    }

    private void totals(String suffix) {
        metrics.put("cardMisery" + suffix, cardMisery);
        metrics.put("recovered" + suffix, recovered);
        metrics.put("relief" + suffix, relief);
        metrics.put("stabilization" + suffix, stabilization);
    }

    /** The turn-seven comparison requires both matched seats to finish that turn active. */
    private void snapshot(GameState state, boolean throughSeven) {
        var owner = state.playerState(focal);
        var advances = owner.getAdvances();
        totals("7");
        metrics.put("through7", throughSeven ? 1 : 0);
        metrics.put("humanBody7", advances.owns(AdvanceId.HUMAN_BODY) ? 1 : 0);
        metrics.put("holyIndulgence7", advances.owns(AdvanceId.HOLY_INDULGENCE) ? 1 : 0);
        metrics.put("markers7", state.getBoard().markerCount(focal));
        metrics.put("cash7", owner.getCash());
        metrics.put("misery7", owner.getMisery().ordinal());
    }

    Map<String, Object> receipt(Integer score) {
        if ((score == null) != (chaosTurn > 0) || !metrics.containsKey("through7")) {
            throw new IllegalStateException("Focal observations disagree with terminal game");
        }
        totals("");
        metrics.put("blackDeathPlays", blackDeathPlays);
        metrics.put("selfHits", selfHits);
        metrics.put("avoidableSelfHarm", avoidableSelfHarm);
        metrics.put("leaderPlays", leaderPlays);
        metrics.put("unfundedCredit", unfundedCredit);
        metrics.put("protectedLeaders", protectedLeaders);
        metrics.put("protectionPaid", protectionPaid);
        metrics.put("trigger", trigger.label);
        metrics.put("chaosTurn", chaosTurn);
        metrics.put("fatalOverride", trigger == Cause.ADVANCE && replacedSafeRecommendation ? 1 : 0);
        return metrics;
    }
}
