import dev.aragos.aor.GameView;
import dev.aragos.aor.ai.BotObservation;
import java.util.Objects;
import java.util.regex.Pattern;

/** One fixed counterparty based on the November 29 aggregate play study. */
public final class HumanStyleRival {
    private static final Pattern HAND_PLAY = Pattern.compile("play hand-[0-9]+(?: protect [0-9]+)?");

    /** Seat is the zero-based public registration index, used to stagger card-buying turns. */
    public static String choose(GameView view, BotObservation observation, String hard, int seat) {
        int turn = Objects.requireNonNullElse(view.getTurnNumber(), 0);
        String proposed = switch (observation.getDecision()) {
            case "buy-tokens" -> {
                int target = switch (turn) {
                    case 1, 3 -> 16;
                    case 2 -> 13;
                    default -> 32;
                };
                int stock = observation.getContext().getOrDefault("stock", 0.0).intValue();
                int affordable = Math.max(0, observation.getAvailableCash() - 10);
                yield "buy-tokens " + Math.min(target, Math.min(stock, affordable));
            }
            case "buy-card" -> "buy-card";
            case "expand" -> Objects.equals(view.getExpansionCardCost(), 3)
                    && Math.floorMod(turn + seat, 3) == 0 ? "buy-expansion-card" : hard;
            case "play-cards" -> HAND_PLAY.matcher(hard).matches()
                    ? hard.split(" protect ", 2)[0] + " protect 5" : hard;
            default -> hard;
        };
        if (proposed.equals(hard)) return hard;
        return observation.getCandidates().stream().anyMatch(c -> proposed.equals(c.getCommand()))
                ? proposed : hard;
    }

    private HumanStyleRival() {}
}
