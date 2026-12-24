import static com.google.common.truth.Truth.assertThat;

import dev.aragos.aor.LeaderId;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Real card windows from a reserved synthetic deal using each count's released Hard policy. */
public final class StrategyLeadersTest {
    private final Map<String, List<PurchaseOptions.Option>> choices;

    private StrategyLeadersTest(int count) throws Exception {
        var arena = new CampaignArena(count, Path.of("web/public/assets/automata"));
        var request = CampaignArena.JSON.valueToTree(Map.of(
            "seed", 92017, "count", count, "seat", 0, "adopters", List.of(),
            "map", "standard", "drawThree", false, "deckModification", false,
            "immediateMasterArtDiscard", false, "initialCard", "any"));
        var decisions = new HashMap<String, List<PurchaseOptions.Option>>();
        arena.play(request, (seat, work, hard) -> {
            if (!work.observation().getDecision().equals("play-cards")
                    || !"leader".equals(StrategyOptions.cardFamily(work, hard))) return hard;
            var slate = StrategyOptions.options("leader", work, hard, Set.of());
            assertThat(slate.getFirst().command()).isEqualTo(hard);
            String reference = hard.split(" ")[1];
            var card = work.view().getHand().stream().filter(c -> c.getReference().equals(reference))
                .findFirst().orElseThrow();
            decisions.put(card.getDefinition().getId(), slate);
            return hard;
        });
        choices = Map.copyOf(decisions);
    }

    private List<PurchaseOptions.Option> offers(LeaderId leader) {
        return choices.get(leader.getCardId());
    }

    private void unfundedDiscountCanBeHeld() {
        var slate = offers(LeaderId.CHARLEMAGNE);
        var selected = new PurchasePilot.Model(Map.of("play", -1.), 0).choose(slate);
        assertThat(selected).isEqualTo("pass");
        assertThat(slate.getFirst().features()).containsAtLeast("unfundedCredit", 1.,
            "retainedCredit", 20., "affordableSaving", 0., "rebate", 0.);
    }

    private void purchaseCanUseCreditBeforeStabilization() {
        var f = offers(LeaderId.MARCO_POLO).getFirst().features();
        assertThat(f).containsAtLeast("affordableSaving", 20., "reservedSaving", 0.,
            "unlocked", 1., "unfundedCredit", 0.);
    }

    private void savingIsCappedAtTheQuotedPrice() {
        var f = offers(LeaderId.MARCO_POLO).getFirst().features();
        assertThat(f).containsAtLeast("retainedCredit", 50., "affordableSaving", 40.);
    }

    private void displayClosesPatronage() {
        var f = offers(LeaderId.ST_BENEDICT).getFirst().features();
        assertThat(f).containsAtLeast("exposed", 0., "displayShield", 20.,
            "patronCredit", 0., "interestedPatrons", 0.);
    }

    private void protectionReducesRivalIncentive() {
        var slate = offers(LeaderId.DIONYSUS_EXIGUUS);
        String hard = slate.getFirst().command();
        var paid = slate.stream().filter(o -> o.command().equals(hard + " protect 5"))
            .findFirst().orElseThrow();
        assertThat(slate.getFirst().features()).containsAtLeast("exposed", 1., "patronCredit", 40.,
            "interestedPatrons", 2., "protection", 0.);
        assertThat(paid.features()).containsAtLeast("patronCredit", 30., "protection", 5.);
    }

    private void avoidSamplingAnEquivalentZeroProtectionCommand() {
        var slate = offers(LeaderId.ST_BENEDICT);
        String selected = new PurchasePilot.Model(Map.of("protection", -1., "play", 1.), 0).choose(slate);
        assertThat(slate.getFirst().command()).isEqualTo(selected + " protect 1");
        assertThat(slate.stream().map(PurchaseOptions.Option::command).toList())
            .doesNotContain(selected + " protect 0");
    }

    private void finalRebateSurvivesWithoutFuturePurchases() {
        var slate = offers(LeaderId.SIR_ISAAC_NEWTON);
        var f = slate.getFirst().features();
        assertThat(f).containsAtLeast("rebate", 40., "reserveSaved", 0.);
        assertThat(f.keySet()).containsNoneOf("retainedCredit", "affordableSaving", "patronCredit");
        assertThat(slate.stream().map(PurchaseOptions.Option::command).toList()).doesNotContain("pass");
    }

    private void finalEscrowHasNoClaimWindow() {
        var slate = offers(LeaderId.SIR_ISAAC_NEWTON);
        var paid = slate.stream().filter(o -> o.command().endsWith(" protect 5")).findFirst().orElseThrow();
        assertThat(paid.features()).containsAtLeast("protection", 5., "finalProtection", 5., "rebate", 40.);
        assertThat(paid.features()).doesNotContainKey("interestedPatrons");
    }

    public static void main(String[] args) throws Exception {
        var three = new StrategyLeadersTest(3);
        three.unfundedDiscountCanBeHeld();
        three.purchaseCanUseCreditBeforeStabilization();
        three.displayClosesPatronage();
        three.protectionReducesRivalIncentive();
        three.finalRebateSurvivesWithoutFuturePurchases();
        three.finalEscrowHasNoClaimWindow();
        var four = new StrategyLeadersTest(4);
        four.savingIsCappedAtTheQuotedPrice();
        four.avoidSamplingAnEquivalentZeroProtectionCommand();
    }
}
