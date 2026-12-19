"""Regression checks on balanced, synthetic, single-pass deal streams."""
from itertools import chain
import json
from math import sqrt
from statistics import NormalDist
import unittest

import evidence


GOOD = (1,) * 20 + (0,) * 180


def deals(gains=GOOD, *, count=4, cell=64, roster="incumbent", withheld=True, cheap=None):
    for seat in range(count):
        for gain in gains:
            arms = dict(hard=dict(win=max(0, -gain), score=1),
                        candidate=dict(win=max(0, gain), score=1))
            if cheap and roster == "incumbent":
                arms["cheap"] = arms[cheap]
            yield dict(seat=seat, count=count, cell=cell, roster=roster,
                       withheld=withheld, result=dict(arms=arms))


def lineups(**kwargs):
    for roster in ("incumbent", "adopting", "mixed", "counter"):
        yield from deals(roster=roster, **kwargs)


def purchase(learner="candidate", combined="candidate", **kwargs):
    for row in deals(**kwargs):
        arms = row["result"]["arms"]
        row["result"]["arms"] = dict(hard=arms["hard"], learner=arms[learner],
                                     combined=arms[combined])
        yield row


class DevelopmentTest(unittest.TestCase):
    def test_adjustment_includes_every_requested_comparison(self):
        estimates = evidence.compare(deals((.5, 0)), {
            "up": ("candidate", "hard"), "down": ("hard", "candidate")})
        self.assertEqual(estimates["up"]["deals"], 8)
        self.assertEqual(estimates["down"]["gain"], -.25)
        self.assertAlmostEqual(estimates["up"]["lower"],
                               .25 - NormalDist().inv_cdf(.975) * .125)

    def test_lineups_have_equal_weight_even_with_different_sample_sizes(self):
        rows = chain(deals((0, 1)), deals((0, -1) * 3, roster="pressure"))
        result = evidence.compare(rows, {"change": ("candidate", "hard")})["change"]
        self.assertEqual(result["gain"], 0)
        self.assertEqual(result["deals"], 32)

    def test_rejects_missing_seat_in_a_development_setup(self):
        rows = (r for r in deals((1, 0)) if r["seat"] != 2)
        with self.assertRaisesRegex(ValueError, "Each focal seat"):
            evidence.compare(rows, {"change": ("candidate", "hard")})

    def test_rejects_invalid_first_place_share(self):
        row = next(deals())
        row["result"]["arms"]["hard"]["win"] = float("nan")
        with self.assertRaisesRegex(ValueError, "finite"):
            evidence.compare([row], {"change": ("candidate", "hard")})

    def test_planning_has_to_improve_on_the_learner(self):
        result = evidence.checkpoint(purchase())
        self.assertEqual(result["winners"], {"4": "learner"})

    def test_planning_can_outperform_both_controls(self):
        result = evidence.checkpoint(purchase(learner="hard"))
        self.assertEqual(result["winners"], {"4": "combined"})

    def test_each_count_can_pass_or_fail_independently(self):
        rows = chain(purchase(count=4, gains=(0, -1)), purchase(count=6, cell=180))
        result = evidence.checkpoint(rows)
        self.assertEqual(result["winners"], {"4": None, "6": "learner"})

    def test_even_a_precise_subpoint_gain_cannot_win(self):
        result = evidence.checkpoint(purchase(gains=(1, 1) + (0,) * 398))
        self.assertGreater(result["counts"]["4"]["learner"]["lower"], 0)
        self.assertIsNone(result["winners"]["4"])


class ScreeningTest(unittest.TestCase):
    def test_inventory_keeps_a_failed_cell(self):
        rows = chain(deals(), deals(cell=65, gains=(-1, 0)))
        result = evidence.screen(rows)
        self.assertEqual(result["eligible"], [64])
        self.assertFalse(result["cells"]["65"]["passed"])
        self.assertAlmostEqual(result["descriptive"]["4"]["gain"], -.2)

    def test_selection_orders_ids(self):
        rows = chain(deals(cell=90), deals(cell=64))
        self.assertEqual(evidence.select(rows), [64, 90])

    def test_one_cell_still_pays_for_all_228_screen_tests(self):
        gains = (1,) * 31 + (-1,) * 27 + (0,) * 122
        self.assertEqual(evidence.select(deals(gains)), [])

    def test_zero_within_seat_variance_is_inconclusive(self):
        self.assertEqual(evidence.select(deals((.25, .25))), [])


class QualificationTest(unittest.TestCase):
    def test_two_counts_and_the_paired_compute_control(self):
        rows = chain(lineups(cheap="hard"), lineups(count=3, cell=0, cheap="hard"))
        result = evidence.final(rows)
        self.assertEqual(result["qualified"], [3, 4])
        self.assertEqual(result["transfer"], [3, 4])

    def test_missing_holdout_blocks_only_the_transfer_claim(self):
        result = evidence.final(lineups(withheld=False))
        self.assertEqual(result["qualified"], [4])
        self.assertEqual(result["transfer"], [])

    def test_compute_cost_requires_an_independent_advantage(self):
        result = evidence.final(lineups(cheap="candidate"))
        self.assertEqual(result["qualified"], [])
        self.assertIsNone(result["counts"]["4"]["tests"]["cheap"]["lower"])

    def test_partial_compute_control_is_invalid(self):
        stream = chain([next(deals())], lineups(cheap="hard"))
        with self.assertRaisesRegex(ValueError, "every incumbent"):
            evidence.final(stream)

    def test_compute_control_can_be_reserved_for_selected_counts(self):
        rows = chain(lineups(cheap="hard"), lineups(count=3, cell=0))
        result = evidence.final(rows)
        self.assertEqual(result["qualified"], [3, 4])
        self.assertIn("cheap", result["counts"]["4"]["tests"])
        self.assertNotIn("cheap", result["counts"]["3"]["tests"])

    def test_compute_control_outside_incumbent_lineup_is_invalid(self):
        row = next(deals(roster="mixed"))
        row["result"]["arms"]["cheap"] = dict(win=0, score=1)
        with self.assertRaisesRegex(ValueError, "only on incumbent"):
            evidence.final([row])

    def test_loss_in_one_lineup_blocks_transfer_despite_a_positive_holdout(self):
        def mixed():
            for roster in ("incumbent", "adopting", "mixed", "counter"):
                yield from deals((-1, 0) if roster == "counter" else GOOD, roster=roster)

        result = evidence.final(mixed())
        self.assertEqual(result["transfer"], [])
        self.assertTrue(result["counts"]["4"]["tests"]["withheld"]["passed"])

    def test_final_reserves_all_40_tests_even_without_extra_compute(self):
        test = evidence.final(lineups())["counts"]["4"]["tests"]["incumbent"]
        expected = .1 - NormalDist().inv_cdf(1 - .025 / 40) * sqrt(.09 / (4 * 199))
        self.assertAlmostEqual(test["lower"], expected)

    def test_sparse_contradiction_can_only_veto_a_positive_primary_bound(self):
        data = lineups(gains=(1,) * 5 + (-1,) + (0,) * 14)
        result = evidence.final(data)
        test = result["counts"]["4"]["tests"]["incumbent"]
        self.assertGreater(test["lower"], 0)
        self.assertGreater(test["bootstrapTailBound"], evidence.FINAL_ALPHA)
        self.assertEqual(result["qualified"], [])

    def test_missing_lineup_rejected(self):
        with self.assertRaisesRegex(ValueError, "all four opponent rosters"):
            evidence.final(deals())

    def test_empty_selection_preserves_incumbent(self):
        result = evidence.final(iter(()))
        self.assertEqual(result["qualified"], [])
        self.assertIn("Keep Hard", evidence.report(evidence.checkpoint(purchase()), result))

    def test_json_round_trip_preserves_decisions_and_disclosures(self):
        raw = [evidence.checkpoint(purchase()), evidence.final(lineups())]
        checkpoint, final = json.loads(json.dumps(raw, allow_nan=False, sort_keys=True))
        report = evidence.report(checkpoint, final)
        self.assertIn("Qualifies for review", report)
        self.assertIn("Transfer supported", report)
        self.assertIn("Excess Chaos", report)
        self.assertIn("strictly below +2.5 points", report)
        self.assertIn("authorize deployment", report)


class ChaosTest(unittest.TestCase):
    def test_one_roster_with_excess_eliminations_vetoes_that_count_only(self):
        def rows():
            for row in lineups():
                candidate = row["result"]["arms"]["candidate"]
                if row["roster"] == "mixed" and not candidate["win"]:
                    candidate["score"] = None
                yield row

        result = evidence.final(chain(rows(), lineups(count=3, cell=0)))
        count = result["counts"]["4"]
        self.assertTrue(all(t["passed"] for t in count["tests"].values()))
        self.assertFalse(count["chaos"]["mixed"]["passed"])
        self.assertEqual(result["qualified"], [3])
        self.assertEqual(result["transfer"], [3])

    def test_a_measured_increase_below_the_limit_can_still_be_uncertain(self):
        def rows():
            for i, row in enumerate(lineups()):
                if 20 <= i < 36:
                    row["result"]["arms"]["candidate"]["score"] = None
                yield row

        test = evidence.final(rows())["counts"]["4"]["chaos"]["incumbent"]
        self.assertAlmostEqual(test["gain"], .02)
        self.assertGreater(test["upper"], .025)
        self.assertFalse(test["passed"])

    def test_shared_eliminations_are_ties_and_zero_discordance_has_a_nonzero_bound(self):
        def rows():
            for row in lineups():
                arms = row["result"]["arms"]
                if not arms["candidate"]["win"]:
                    arms["candidate"]["score"] = arms["hard"]["score"] = None
                yield row

        test = evidence.final(rows())["counts"]["4"]["chaos"]["incumbent"]
        self.assertEqual(test["candidateOnly"], 0)
        self.assertEqual(test["hardOnly"], 0)
        self.assertAlmostEqual(test["upper"], 1 - (.025 / 40 / 2) ** (1 / 800))
        self.assertTrue(test["passed"])

    def test_few_pairs_cannot_establish_safety_even_if_nobody_enters_chaos(self):
        result = evidence.final(lineups(gains=(1, 0) * 30))
        count = result["counts"]["4"]
        self.assertTrue(all(t["passed"] for t in count["tests"].values()))
        self.assertFalse(count["chaos"]["incumbent"]["passed"])
        self.assertEqual(result["qualified"], [])

    def test_safety_estimate_weights_unequal_setup_sizes_equally(self):
        def rows():
            yield from lineups()
            for row in lineups(cell=65, gains=(0, 1)):
                if not row["result"]["arms"]["candidate"]["win"]:
                    row["result"]["arms"]["candidate"]["score"] = None
                yield row

        test = evidence.final(rows())["counts"]["4"]["chaos"]["incumbent"]
        self.assertEqual(test["candidateOnly"], 4)
        self.assertEqual(test["deals"], 808)
        self.assertEqual(test["gain"], .25)
        self.assertFalse(test["passed"])

    def test_prevented_eliminations_offset_new_eliminations(self):
        def rows():
            for i, row in enumerate(lineups()):
                if i < 40:
                    row["result"]["arms"]["hard"]["score"] = None
                elif i < 48:
                    row["result"]["arms"]["candidate"]["score"] = None
                yield row

        test = evidence.final(rows())["counts"]["4"]["chaos"]["incumbent"]
        self.assertEqual(test["candidateOnly"], 8)
        self.assertEqual(test["hardOnly"], 40)
        self.assertAlmostEqual(test["gain"], -.04)
        self.assertGreater(test["upper"], test["gain"])
        self.assertTrue(test["passed"])


if __name__ == "__main__":
    unittest.main()
