"""Regression checks for archived selection and sealed sample sizing."""

from argparse import Namespace
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from campaign import BASE, FILES, save
from ledger import DAY, FINAL_RESERVE, WEEK_LIMIT, BudgetLimit, Ledger
from population import Population, policy_id
from qualification import freeze, sample_size
from unattended import Runner


class PopulationAndQualificationTest(unittest.TestCase):
    def test_market_aliases_share_a_policy_identity(self):
        self.assertEqual(policy_id("market"), policy_id(BASE))
        self.assertNotEqual(policy_id("shipped"), policy_id(BASE))

    def test_population_retains_release_and_champion_when_archive_grows(self):
        population = Population("market", 3)
        for index in range(1, 12):
            candidate = dict(BASE, earlyShift=index / 100)
            population.update({
                "candidate": candidate, "family": "initiative", "parents": [population.champion],
                "confirmation": {"qualified": True}, "releaseCheck": True,
            })

        self.assertEqual(len(population.active), 8)
        self.assertIn(policy_id("market"), population.active)
        self.assertEqual(population.champion, policy_id(dict(BASE, earlyShift=.11)))
        self.assertGreater(len(population.records), len(population.active))

    def test_confirmation_against_parent_alone_does_not_replace_release(self):
        population = Population("market", 3)
        control = population.champion
        population.update({
            "candidate": dict(BASE, earlyShift=.10), "family": "initiative", "parents": [control],
            "confirmation": {"qualified": True}, "releaseCheck": False,
        })
        self.assertEqual(population.champion, control)

    def test_recombined_policy_needs_a_gain_against_both_components(self):
        population = Population("market", 4)
        release = population.champion
        population.update({
            "candidate": dict(BASE, markerScale=1.1), "family": "recombine",
            "parents": [release, policy_id("shipped")],
            "confirmation": {"qualified": True}, "releaseCheck": True,
            "componentChecks": {policy_id("shipped"): {"qualified": False}},
        })
        self.assertEqual(population.champion, release)

    def test_sealed_banks_round_up_without_exceeding_the_next_complete_stratum(self):
        for setups in (56, 64):
            minimum = sample_size(setups, {"pairs": 4096, "se": .002})
            maximum = sample_size(setups, None)
            self.assertGreaterEqual(minimum["pairs"], 16_384)
            self.assertLess(maximum["pairs"], 65_536 + 4 * setups)
            self.assertEqual(maximum["pairs"] % (4 * setups), 0)
            self.assertGreater(maximum["detectableGain"], .01)

    def test_discovery_keeps_the_last_week_final_allocation_available(self):
        with TemporaryDirectory() as temp:
            ledger = Ledger(Path(temp) / "campaign.sqlite")
            ledger.charge({"final": False}, "mac", WEEK_LIMIT - FINAL_RESERVE, 3)
            with self.assertRaises(BudgetLimit):
                ledger.charge({"final": False}, "mac", 1, 3)
            ledger.charge({"final": True}, "callisto", FINAL_RESERVE, 3)

    def test_scheduler_runs_four_allocations_then_starts_finals_without_calendar_waits(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            save(root / "bundle/baselines.json", {
                "counts": {str(count): {"policy": "market"} for count in range(3, 7)},
            })
            ledger = Ledger(root / "campaign.sqlite")
            start = ledger.start("bundle", now=100)
            runner = Runner(Namespace(output=root), ledger, "bundle", None, pilot=False)
            discovery_ends = []
            finals = []
            with ExitStack() as stack:
                stack.enter_context(patch("unattended.stage"))
                stack.enter_context(patch("unattended.time.time", return_value=start))
                stack.enter_context(patch.object(runner, "checkpoint"))
                stack.enter_context(patch.object(runner, "develop",
                    side_effect=lambda *_: discovery_ends.append(runner.until)))
                sleep = stack.enter_context(patch("unattended.time.sleep"))
                stack.enter_context(patch("unattended.freeze", return_value={"finalists": {}}))
                stack.enter_context(patch("unattended.qualify",
                    side_effect=lambda *_, **__: finals.append(runner.until) or {}))
                runner.run()

            self.assertEqual(discovery_ends, [start + 25 * DAY] * 4)
            sleep.assert_not_called()
            self.assertEqual(finals, [start + 28 * DAY])

    def test_registration_is_written_once_before_comparisons(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            save(root / "bundle/baselines.json", {"counts": {"3": {"sha256": "release"}}})
            save(root / "bundle/assets" / FILES[3], {})
            population = Population("market", 3)
            original = freeze(root, "bundle", {3: population}, {3: 64}, pilot=True)

            population.update({
                "candidate": dict(BASE, earlyShift=.10), "family": "initiative",
                "parents": [population.champion], "confirmation": {"qualified": True},
            })
            self.assertEqual(freeze(root, "bundle", {3: population}, {3: 64}, pilot=True), original)
            with self.assertRaisesRegex(ValueError, "different evaluator"):
                freeze(root, "other", {3: population}, {3: 64}, pilot=True)


if __name__ == "__main__":
    unittest.main()
