import dev.aragos.aor.CardChoiceView;
import dev.aragos.aor.PlayerId;
import java.util.Comparator;

/** Redirect an already chosen plague toward the strongest rival, charging for damage to oneself. */
public final class ChallengerPlagueLeader implements ChallengerPolicy {
    public String apply(ReleasedHard.Decision work, String hard) {
        if (!hard.contains(" area ")) return hard;
        var self = new PlayerId(work.observation().getPlayerId());
        var rival = work.view().getScores().stream()
                .filter(s -> !self.equals(s.getPlayer()) && s.getTotal() != null)
                .max(Comparator.comparingInt(s -> s.getTotal())).map(s -> s.getPlayer()).orElse(null);
        if (rival == null) return hard;
        for (var card : work.view().getCardOffers()) {
            var actual = card.getChoices().stream().filter(c -> hard.equals(c.getCommand())).findFirst();
            if (actual.isEmpty() || card.getChoices().stream().noneMatch(c -> !c.getBoardLosses().isEmpty())) continue;
            return card.getChoices().stream().filter(c -> c.getCommand() != null && c.getCommand().contains(" area "))
                    .filter(c -> score(c, self, rival) > score(actual.get(), self, rival))
                    .max(Comparator.comparingInt(c -> score(c, self, rival))).map(CardChoiceView::getCommand).orElse(hard);
        }
        return hard;
    }
    private static int score(CardChoiceView choice, PlayerId self, PlayerId rival) {
        return choice.getBoardLosses().stream().mapToInt(loss ->
                (loss.getMarkerControlLost() ? 4 : loss.getTokensRemoved()) *
                        (self.equals(loss.getOwner()) ? -3 : rival.equals(loss.getOwner()) ? 3 : 1)).sum();
    }
}
