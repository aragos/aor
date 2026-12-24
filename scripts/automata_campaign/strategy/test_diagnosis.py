"""Synthetic, seat-balanced receipts for the automated paired-game diagnosis."""
from itertools import chain
import json
import unittest

import design
import diagnosis


CONFIG = {"cells": [
    dict(count=3, map="standard", drawThree=False, activeVersion="three"),
    dict(count=4, map="standard", drawThree=False, activeVersion="four"),
    dict(count=4, map="standard", drawThree=True),
    dict(count=3, map="european", drawThree=False),
]}
CONTRAST = {"gain": ("candidate", "hard")}


def arm(win=0., trigger="survived", **changes):
    observed = dict.fromkeys(design.MEASURES, 0)
    eliminated = trigger != "survived"
    observed.update(trigger=trigger, chaosTurn=10 if eliminated else 0,
                    through7=1, fatalOverride=0)
    observed.update(changes)
    return dict(win=win, score=None if eliminated else 0, turns=12, diagnostics=observed,
                switches=1, opportunities=2, nodes=2, nanos=800)


def stream(pairs, cell=0, roster="incumbent", other="other"):
    count = CONFIG["cells"][cell]["count"]
    for seat in range(count):
        for i, (left, right) in enumerate(pairs):
            arms = {"candidate": left, "hard": right, other: right}
            yield dict(seed=100 + seat * len(pairs) + i, seat=seat, cell=cell, count=count,
                       roster=roster, withheld=False, result=dict(arms=arms))


def details(rows):
    return diagnosis.analyze(rows, CONFIG, CONTRAST)["contrasts"]["gain"]["counts"]


class DiagnosisTest(unittest.TestCase):
    def test_card_counts_include_eliminated_players_and_separate_table_sizes(self):
        pairs = [(arm(blackDeathPlays=1, selfHits=1, avoidableSelfHarm=1), arm()),
                 (arm(trigger="advance", through7=0, chaosTurn=5, leaderPlays=2,
                      protectedLeaders=1, protectionPaid=5), arm(leaderPlays=1, unfundedCredit=1))]
        counts = details(chain(stream(pairs), stream(pairs, 1)))
        for count in (3, 4):
            with self.subTest(count=count):
                result = counts[str(count)]
                self.assertEqual(result["left"]["cardPlay"], dict(
                    blackDeathPlays=count, selfHits=count, avoidableSelfHarm=count,
                    leaderPlays=2 * count, unfundedCredit=0, protectedLeaders=count,
                    protectionPaid=5 * count))
                self.assertEqual(result["right"]["cardPlay"]["unfundedCredit"], count)

    def test_markdown_uses_each_arms_own_card_denominators_and_marks_missing_rates(self):
        pairs = [(arm(blackDeathPlays=1, selfHits=1, avoidableSelfHarm=1), arm()),
                 (arm(blackDeathPlays=1, selfHits=1),
                  arm(leaderPlays=2, unfundedCredit=1, protectedLeaders=2, protectionPaid=15))]
        summary = diagnosis.analyze(stream(pairs), CONFIG, CONTRAST)
        report = diagnosis.report("confirm", json.loads(json.dumps(summary, sort_keys=True)))
        self.assertIn("| 3 | candidate | 6 | 6 (100.0%) | 3 (50.0%) | 0 | — | — | $0 |", report)
        self.assertIn("| 3 | hard | 0 | — | — | 6 | 3 (50.0%) | 6 (100.0%) | $45 |", report)

    def test_decomposition_uses_all_deals_and_preserves_split_wins_in_each_group(self):
        result = details(stream([
            (arm(.5), arm()),
            (arm(trigger="cards"), arm(1)),
            (arm(.5), arm(trigger="stabilization")),
            (arm(trigger="other"), arm(trigger="finalCards")),
        ]))["3"]
        self.assertEqual(12, result["deals"])
        self.assertEqual(3, result["bothSurvive"])
        self.assertEqual(3, result["bothChaos"])
        self.assertEqual(3, result["leftOnlyChaos"])
        self.assertEqual(3, result["rightOnlyChaos"])
        self.assertEqual(0., result["gain"]["mean"])
        self.assertEqual(-.125, result["oneEliminatedGain"]["mean"])
        self.assertEqual(.125, result["survivorGain"]["mean"])

    def test_more_frequent_lineup_does_not_dominate_effects_or_turn_seven(self):
        rows = chain(stream([(arm(1, humanBody7=1), arm())] * 2),
                     stream([(arm(trigger="cards"), arm(1))] * 6, roster="mixed"))
        result = details(rows)["3"]
        self.assertEqual(24, result["deals"])
        self.assertEqual(1, result["setups"])
        self.assertEqual(.5, result["left"]["turn7"]["humanBody7"])
        self.assertEqual(.5, result["left"]["chaos"])
        self.assertEqual(0., result["gain"]["mean"])
        self.assertEqual(.5, result["survivorGain"]["mean"])

    def test_same_setup_uses_actual_options_and_rosters_across_counts(self):
        good, bad = [(arm(1), arm())] * 2, [(arm(), arm(1))] * 2
        rows = chain(stream(good), stream(bad, roster="mixed"), stream(bad, 3),
                     stream(good, 1), stream(bad, 2))
        result = details(rows)
        for count in ("3", "4"):
            self.assertEqual(1, result[count]["sharedSetups"])
            self.assertEqual(1, result[count]["sharedGain"]["mean"])
            self.assertEqual(1, result[count]["losingSetups"])
        self.assertEqual(0., result["4"]["gain"]["mean"])

    def test_comparison_without_shared_setups_omits_control(self):
        pairs = [(arm(), arm())] * 2
        rows = chain(stream(pairs), stream(pairs, cell=2))
        self.assertIsNone(details(rows)["3"]["sharedGain"])

    def test_early_measures_share_the_same_matched_survivors(self):
        rows = stream([
            (arm(cardMisery7=5), arm(cardMisery7=3)),
            (arm(trigger="cards", through7=0, chaosTurn=5), arm(cardMisery7=15)),
            (arm(cardMisery7=20), arm(trigger="other", through7=0, chaosTurn=3)),
        ])
        result = details(rows)["3"]
        self.assertEqual(3, result["through7"])
        self.assertAlmostEqual(5, result["left"]["turn7"]["cardMisery7"])
        self.assertAlmostEqual(3, result["right"]["turn7"]["cardMisery7"])

    def test_absent_snapshot_does_not_look_like_zero_damage(self):
        result = details(stream([(arm(), arm(through7=0))] * 2))["3"]
        self.assertIsNone(result["left"]["turn7"]["cardMisery7"])

    def test_loss_trigger_subset_requires_the_other_policy_to_place_first(self):
        rows = stream([(arm(trigger="finalCards"), arm(.5)), (arm(trigger="finalCards"), arm())])
        result = details(rows)["3"]["left"]
        self.assertEqual(6, result["triggers"]["finalCards"])
        self.assertEqual(3, result["losses"]["finalCards"])

    def test_unsafe_override_is_actionable_even_without_a_win_difference(self):
        rows = stream([(arm(trigger="advance", fatalOverride=1), arm()), (arm(), arm())])
        summary = diagnosis.analyze(rows, CONFIG, CONTRAST)
        result = summary["contrasts"]["gain"]["counts"]["3"]
        self.assertEqual("survival", summary["followUp"]["3"])
        self.assertEqual(3, result["left"]["fatalOverrides"])
        self.assertEqual(dict(seed=100, cell=0, roster="incumbent", seat=0, turn=10),
                         result["left"]["fatalExample"])

    def test_extra_chaos_can_trigger_survival_despite_winning_more(self):
        pairs = [(arm(trigger="cards"), arm()), (arm(1), arm())] * 12
        result = details(stream(pairs))["3"]
        self.assertGreater(result["gain"]["mean"], 0)
        self.assertGreater(result["extraChaos"]["lower"], 0)
        self.assertEqual("survival", result["followUp"])

    def test_survivor_deficit_routes_the_primary_contrast_to_economy(self):
        pairs = [(arm(), arm(1)), (arm(), arm())] * 12
        summary = diagnosis.analyze(stream(pairs), CONFIG,
                                    {**CONTRAST, "another": ("hard", "candidate")})
        self.assertEqual("economy", summary["followUp"]["3"])
        self.assertEqual("ordinary", summary["contrasts"]["another"]["counts"]["3"]["followUp"])

    def test_sparse_or_zero_variance_differences_do_not_trigger_sampling(self):
        for pairs in [[(arm(), arm(1)), (arm(), arm())], [(arm(), arm(1))] * 3]:
            with self.subTest(pairs=pairs):
                result = details(stream(pairs))["3"]
                self.assertEqual("ordinary", result["followUp"])

    def test_markdown_retains_primary_only_for_unlisted_comparisons_after_json_reload(self):
        summary = diagnosis.analyze(stream([(arm(), arm())] * 2), CONFIG,
                                    {**CONTRAST, "another": ("hard", "other")})
        encoded = json.dumps(summary, sort_keys=True, allow_nan=False)
        report = diagnosis.report("confirm", json.loads(encoded))
        self.assertIn("candidate minus hard", report)
        self.assertNotIn("hard minus other", report)
        self.assertIn("exploratory", report)

    def test_planner_control_compares_extra_work_with_the_quicker_policy(self):
        summary = diagnosis.analyze(stream([(arm(), arm())] * 2), CONFIG,
                                    {**CONTRAST, "compute": ("candidate", "other")})
        report = diagnosis.report("final-planning", summary)
        self.assertIn("candidate minus other", report)
        self.assertIn("Planning nodes", report)

    def test_ablation_reports_each_available_card_policy_comparison(self):
        for key in ("without-black-death", "without-leader"):
            with self.subTest(key=key):
                rows = stream([(arm(), arm())] * 2, other=key)
                summary = diagnosis.analyze(rows, CONFIG,
                                            {**CONTRAST, "over-" + key: ("candidate", key)})
                report = diagnosis.report("ablation", summary)
                self.assertIn("candidate minus " + key, report)

    def test_selected_loss_findings_are_grounded_in_matching_replays(self):
        pairs = [(arm(trigger="cards"), arm(1, recovered7=2)),
                 (arm(trigger="advance", fatalOverride=1), arm(.5, recovered7=2)),
                 (arm(), arm())] * 6
        summary = diagnosis.analyze(stream(pairs), CONFIG, CONTRAST)
        report = diagnosis.report("screen", summary)
        self.assertIn("seed `101`", report)
        self.assertIn("18 of 36 selected losses", report)
        self.assertIn("recovered fewer spaces", report)

    def test_missing_seat_does_not_produce_a_diagnosis(self):
        rows = stream([(arm(), arm())] * 2)
        with self.assertRaisesRegex(ValueError, "Each focal seat"):
            details(row for row in rows if row["seat"] != 2)


if __name__ == "__main__":
    unittest.main()
