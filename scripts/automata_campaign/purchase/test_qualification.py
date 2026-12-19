"""Independent purchase tests on deterministic, balanced synthetic deal banks."""
from collections import Counter
import unittest

if __package__:
    from . import qualification as q
else:
    import qualification as q


# 4 seats × 180 deals. A 10 pp gain clears the qualification risk check.
GOOD = (1,) * 18 + (0,) * 162


def bank(stage="risk", roster="incumbent", cell=64, gains=GOOD, withheld=True, count=4):
    for seat in range(count):
        for gain in gains:
            arms = {"hard": {"win": max(-gain, 0)}, "learner": {"win": max(gain, 0)}}
            yield dict(stage=stage, roster=roster, count=count, cell=cell, seat=seat,
                       withheld=withheld, result=dict(arms=arms))


def final(**kwargs):
    for roster in q.ROSTERS:
        yield from bank("final", roster, **kwargs)


def planned(share):
    return dict(win=share, switches=1, opportunities=4, nodes=5,
                nanos=1_500_000, maxNanos=1_000_000)


class PairedEstimationTest(unittest.TestCase):
    def test_fractional_ties_and_equal_deals_remain_in_the_denominator(self):
        stats = q._seat(Counter([1 / 3, 0, -.5]))
        self.assertAlmostEqual(-1 / 18, stats.gain)
        self.assertEqual((3, 1, 1), (stats.deals, stats.better, stats.worse))

    def test_equal_seat_variance_uses_independent_paired_differences(self):
        first = q._seat(Counter([0, 1]))   # var(mean) = .25
        second = q._seat(Counter([-1, 1]))  # var(mean) = 1
        stats = q._pool([first, second])
        self.assertAlmostEqual(.25, stats.gain)
        self.assertAlmostEqual(1.25 / 4, stats.variance)

    def test_setups_weight_equally_despite_different_sample_sizes(self):
        stats = q._pool([q._seat(Counter([0, 1])), q._seat(Counter([-1, 0] * 5))])
        self.assertEqual(0, stats.gain)

    def test_missing_seat_fails_before_estimation(self):
        with self.assertRaisesRegex(ValueError, "Each focal seat"):
            q.select(lambda: (r for r in bank() if r["seat"] != 3))

    def test_unbalanced_seats_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unbalanced seat"):
            q.select(lambda: list(bank())[1:])

    def test_risk_adjustment_stays_fixed_even_with_only_one_cell_in_test_fixture(self):
        # +2.22 pp, nominal lower above -5 pp, simultaneous lower below -5 pp.
        mixed = (1,) * 31 + (-1,) * 27 + (0,) * 122
        self.assertEqual([], q.select(lambda: bank(gains=mixed)))

    def test_zero_variance_in_every_seat_cannot_pass_positive_gain(self):
        self.assertEqual([], q.select(lambda: bank(gains=(1 / 3,) * 5)))

    def test_select_is_sorted_and_ignores_other_banks(self):
        def rows():
            yield from bank(cell=98)
            yield from bank(cell=94)
            yield from bank(cell=100, gains=(0, -1))
            yield from final(cell=64)

        self.assertEqual([94, 98], q.select(rows))

    def test_point_floor_and_strict_bound_use_win_share_units(self):
        marginal = q.Estimate(100, .01, .0001, 1, 0)
        self.assertTrue(q._eligible(marginal))
        self.assertFalse(marginal.clears(q.RISK_Z, marginal.lower(q.RISK_Z)))

    def test_noninferiority_margin_for_nonincumbent_rosters(self):
        safe = q.Estimate(7200, -.005, .005 ** 2, 20, 50)
        self.assertTrue(q._passes("counter", safe))
        self.assertFalse(q._passes("incumbent", safe))


class QualificationReportTest(unittest.TestCase):
    def test_risk_only_preserves_failed_setups_and_defers_confirmation(self):
        result = q.report(lambda: bank(gains=(0, -1)))
        self.assertIn("no setups cleared risk", result)
        self.assertIn("| Skip |", result)

    def test_unmodified_four_player_model_reports_transfer_for_other_counts(self):
        text = q.report(lambda: bank(count=3, cell=0))
        self.assertIn("| 3 | 1 | 540 | +10.00", text)
        self.assertIn("independent results pending", text)

    def test_final_only_reports_one_eligible_group_without_requiring_risk_rows(self):
        self.assertIn("Transfer supported", q.report(final))

    def test_without_any_withheld_cell_qualification_can_pass_but_transfer_cannot(self):
        result = q.report(lambda: final(withheld=False))
        self.assertIn("passes the four-roster gate", result)
        self.assertIn("Transfer is inconclusive", result)

    def test_counter_loss_blocks_transfer_despite_a_positive_withheld_subset(self):
        def rows():
            for roster in q.ROSTERS:
                gains = (-1, 0) if roster == "counter" else GOOD
                yield from bank("final", roster, gains=gains)

        self.assertIn("Transfer unestablished", q.report(rows))

    def test_unselected_setups_cannot_enter_final(self):
        def rows():
            yield from bank(cell=64)
            yield from final(cell=65)

        with self.assertRaisesRegex(ValueError, "same frozen setups"):
            q.report(rows)

    def test_no_final_decision_on_a_partial_roster(self):
        with self.assertRaisesRegex(ValueError, "all four opponent rosters"):
            q.report(lambda: bank(stage="final"))

    def test_plan_combination_preserves_deal_level_interaction(self):
        arms = dict(hard=planned(0), learner=planned(.5), plan=planned(1), combined=planned(0))
        effects = q._effects(arms)
        self.assertEqual(-1.5, effects["Interaction"])
        self.assertEqual(-.5, effects["Combined minus learner"])

    def test_reporting_accepts_one_pass_ledger_and_labels_latency_scope(self):
        def all_rows():
            yield from bank()
            yield from final()
            for row in bank(stage="planning"):
                row["result"]["arms"] = {name: planned(0) for name in q.PLANNING_ARMS}
                yield row

        rows = all_rows()
        text = q.report(lambda: rows)
        self.assertIn("Transfer supported", text)
        self.assertIn("Setup risk checks", text)
        self.assertIn("| 25.0% | 3,600 | 1.500 | 1.000 |", text)
        self.assertIn("Browser latency", text)


if __name__ == "__main__":
    unittest.main()
