import dev.aragos.aor.*;
import java.util.List;

/** Enumerate allowed four-player openings from the release engine's setup owner. */
public final class VariantInventory {
    public static void main(String[] args) {
        for (var map : MapRule.values()) {
            for (boolean draw : List.of(false, true)) {
                for (boolean deck : List.of(false, true)) {
                    for (var initial : InitialCardRule.values()) {
                        for (boolean discard : List.of(false, true)) {
                            var rules = new RuleOptions(deck, initial, discard, map, draw);
                            System.out.println(String.join(",", map.getCommandValue(), "" + draw, "" + deck,
                                    initial.getCommandValue(), "" + discard, "" + rules.supportsInitialDeal(4)));
                        }
                    }
                }
            }
        }
    }
}
