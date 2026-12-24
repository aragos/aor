import dev.aragos.aor.CardBoardLossView;
import dev.aragos.aor.CardChoiceKind;
import dev.aragos.aor.CardChoiceView;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.ScoreView;
import dev.aragos.aor.Stage;
import dev.aragos.aor.ai.BotCandidate;
import dev.aragos.aor.ai.BotEconomicFeature;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

/** Black Death decisions use only the acting seat's offered areas and public losses. */
final class StrategyEvents {
    /** Certain reductions of marker control and returns of existing squares, before replacements. */
    record Loss(int markers, int tokens) {
        static final Loss NONE = new Loss(0, 0);

        Loss plus(Loss other) {
            return new Loss(markers + other.markers, tokens + other.tokens);
        }

        boolean covers(Loss other) {
            return markers >= other.markers && tokens >= other.tokens;
        }
    }

    record Area(Loss own, Map<PlayerId, Loss> rivals) {
        static Area from(List<CardBoardLossView> losses, PlayerId actor, Set<PlayerId> activeRivals) {
            var byOwner = new HashMap<PlayerId, Loss>();
            for (var row : losses) {
                var loss = new Loss(row.getMarkerControlLost() ? 1 : 0, row.getTokensRemoved());
                byOwner.merge(row.getOwner(), loss, Loss::plus);
            }
            var own = byOwner.getOrDefault(actor, Loss.NONE);
            byOwner.keySet().retainAll(activeRivals);
            return new Area(own, Map.copyOf(byOwner));
        }

        /**
         * Strictly fewer own losses on at least one count, no more on either, and at least as
         * many on both counts for each active rival. This comparison ignores province values.
         */
        boolean saferThan(Area current) {
            return !own.equals(current.own) && current.own.covers(own)
                && current.rivals.entrySet().stream().allMatch(entry ->
                    rivals.getOrDefault(entry.getKey(), Loss.NONE).covers(entry.getValue()));
        }
    }

    static List<PurchaseOptions.Option> options(ReleasedHard.Decision work, List<BotCandidate> candidates) {
        var projection = new StrategyEvents(work, candidates);
        return candidates.stream().map(projection::project).toList();
    }

    private final Set<PlayerId> leaders;
    private final Map<String, Area> areas;
    private final double late;
    private final boolean last;

    private StrategyEvents(ReleasedHard.Decision work, List<BotCandidate> candidates) {
        var actor = new PlayerId(work.observation().getPlayerId());
        var rivals = work.view().getScores().stream()
            .filter(score -> score.getTotal() != null && !score.getPlayer().equals(actor))
            .collect(Collectors.toMap(ScoreView::getPlayer, ScoreView::getTotal));
        int highest = rivals.values().stream().mapToInt(Integer::intValue).max().orElse(0);
        leaders = rivals.entrySet().stream().filter(entry -> entry.getValue() == highest)
            .map(Map.Entry::getKey).collect(Collectors.toSet());
        var quotes = work.view().getCardOffers().stream().flatMap(offer -> offer.getChoices().stream())
            .filter(choice -> choice.getKind() == CardChoiceKind.AREA && choice.getCommand() != null)
            .collect(Collectors.toMap(CardChoiceView::getCommand, CardChoiceView::getBoardLosses));
        var targets = new LinkedHashMap<String, Area>();
        for (var candidate : candidates) {
            var command = candidate.getCommand();
            if (command.equals("pass")) continue;
            var losses = quotes.get(command);
            if (losses == null) throw new IllegalArgumentException("Missing area quote for " + command);
            targets.put(command, Area.from(losses, actor, rivals.keySet()));
        }
        areas = Map.copyOf(targets);
        late = work.observation().getContext().getOrDefault("endgame", 0.0);
        last = work.view().getStage() == Stage.FINAL_CARD_PLAY;
    }

    private PurchaseOptions.Option project(BotCandidate candidate) {
        var command = candidate.getCommand();
        if (command.equals("pass")) return new PurchaseOptions.Option(command, Map.of("play", 0.0), 0);
        var area = areas.get(command);
        var total = area.rivals.values().stream().reduce(Loss.NONE, Loss::plus);
        var leading = leaders.stream().map(id -> area.rivals.getOrDefault(id, Loss.NONE))
            .reduce(Loss.NONE, Loss::plus);
        var features = candidate.getFeatures();
        var f = new LinkedHashMap<String, Double>();
        f.put("play", 1.0);
        f.put("ownMarkers", (double) area.own.markers);
        f.put("ownTokens", (double) area.own.tokens);
        f.put("rivalMarkers", (double) total.markers);
        f.put("rivalTokens", (double) total.tokens);
        f.put("rivalsHit", (double) area.rivals.size());
        f.put("leaderMarkers", (double) leading.markers);
        f.put("leaderTokens", (double) leading.tokens);
        // Existing control-unit estimates value squares by market size. Other includes neutrals.
        f.put("ownLoss", Math.abs(features.getOrDefault(BotEconomicFeature.AREA_OWN_LOSS.getKey(), 0.0)));
        f.put("otherLoss", features.getOrDefault(BotEconomicFeature.AREA_OPPONENT_LOSS.getKey(), 0.0));
        boolean avoidable = areas.values().stream().anyMatch(other -> other.saferThan(area));
        f.put("avoidableSelfHarm", avoidable ? 1.0 : 0.0);
        f.put("latePlay", late);
        f.put("lateMargin", late * (leading.markers - area.own.markers));
        f.put("finalMargin", last ? (double) leading.markers - area.own.markers : 0.0);
        // Black Death pays no cash. The candidate's cash advantage is stabilization saved.
        f.put("reserveSaved", last ? 0.0 : features.getOrDefault("cash", 0.0));
        return new PurchaseOptions.Option(command, Collections.unmodifiableMap(f), 0);
    }
}
