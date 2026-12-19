"""Study partition, routing, frozen-mask and interrupted-run checks."""
import asyncio
from collections import Counter
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import pilot, prepare, study, study_design as design
else:
    import pilot
    import prepare
    import study
    import study_design as design


def inventory():
    # Only counts and order matter for the scheduler. Actual play uses hosted routes.
    return [dict(count=count, map="standard", drawThree=False)
            for count, size in ((3, 64), (4, 60), (5, 56), (6, 48)) for _ in range(size)]


def result(stage, idx):
    def arm(win):
        return dict(win=win, switches=1, opportunities=2, nanos=5, maxNanos=4, nodes=0,
                    digest="a"*64, discussion="", steps=20)
    arms = dict(hard=arm(0), learner=arm(int(idx < 4)))
    if stage == "planning":
        arms.update(plan=arm(1), combined=arm(0))
    return dict(arms=arms, executions=len(arms))


class PreparationTest(unittest.TestCase):
    def test_qualification_command_forwards_the_original_pilot(self):
        with patch.object(prepare, "prepare") as freeze:
            prepare.main(["new", "--jdk", "jdk", "--evidence", "checks",
                          "--qualify-pilot", "original"])
        freeze.assert_called_once_with(Path("new").resolve(), Path("jdk").resolve(),
                                       Path("checks").resolve(), pilot_dir=Path("original"))


class DesignTest(unittest.TestCase):
    def test_final_rotations_reach_minimums_even_for_partial_masks(self):
        for count in design.COUNTS:
            for size in range(1, 65):
                banks = design.finals({count: range(size)})
                self.assertEqual(4, len(banks))
                for deals in banks.values():
                    self.assertEqual(0, deals % (count * size))
                    self.assertGreaterEqual(deals, max(7200, 120 * size))
                    self.assertLess(deals - count * size, max(7200, 120 * size))

    def test_only_eligible_cells_are_scheduled_in_final(self):
        c = {"selected": {4: [65, 67, 70]}}
        assigned = [design.assignment(c, "final", "final-4-counter", i) for i in range(120)]
        self.assertEqual(Counter({(cell, seat, "counter"): 10
                                  for cell in (65, 67, 70) for seat in range(4)}), Counter(assigned))

    def test_empty_mask_has_no_fallback(self):
        self.assertEqual({}, design.finals({3: [], 4: [], 5: [], 6: []}))

    def test_disjoint_seed_check_rejects_known_overlap(self):
        config = dict(cells=inventory(), namespace="example")
        with self.assertRaisesRegex(ValueError, "collision"):
            design.check_streams(config, [design.seed("example", "planning-4-incumbent", 0)])

    def test_counters_do_not_change_the_released_market_mask(self):
        cell = dict(count=6, adopters=list(range(6)), cardSurplus=False)
        conf = dict(namespace="test", cells=[cell], selected={6: [0]})
        jobs = [design.job(conf, "final", f"final-6-{r}", 0, {}) for r in design.ROSTERS]
        self.assertTrue(all(j["adopters"] == list(range(6)) for j in jobs))
        self.assertEqual(4, len({j["seed"] for j in jobs}))

    def test_validation_rejects_planning_work_in_fast_arm(self):
        receipt = result("risk", 0)
        receipt["arms"]["learner"]["nodes"] = 1
        with self.assertRaisesRegex(ValueError, "Search"):
            design.validate({"stage": "risk"}, receipt)

    def test_verification_ignores_only_clock_measurements(self):
        one, two = result("planning", 0), result("planning", 0)
        two["arms"]["plan"]["nanos"] += 1
        self.assertEqual(study.deterministic(one), study.deterministic(two))


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        pilot.save(self.root / "manifest.json", {})
        self.conf = dict(cells=[dict(count=4, map="standard", drawThree=True)],
                         namespace="mini", all={4: [0]})
        self.banks = {"planning": {"planning-4-incumbent": 8}, "risk": {"risk-4-incumbent": 32}}

    def resume(self):
        return pilot.Ledger(self.db, "test", banks=dict(self.banks), costs=design.COST,
                            limit=design.LIMIT)

    def test_missing_risk_receipts_block_selection(self):
        with self.assertRaisesRegex(ValueError, "risk"):
            study.freeze_final(self.root, self.conf, self.resume())

    def test_resume_partial_final_keeps_mask_and_never_reopens_completed_deal(self):
        # Freeze a tiny bank with clear gains, then simulate a crash after one final receipt.
        class FakeWorker:
            name = "local"
            calls = []

            async def play(self, req):
                self.calls.append(req["roster"])
                return result(req["stage"], req["seat"])

            async def close(self):
                pass

        def small_finals(selected):
            return {f"final-4-{r}": 8 for r in design.ROSTERS if selected[4]}

        ledger = self.resume()
        for stage in self.banks:
            for key in ledger.pending(stage):
                ledger.finish(ledger.reserve(key, "local"), result(stage, key[-1] // 6))
        with patch.object(design, "finals", small_finals):
            study.freeze_final(self.root, self.conf, ledger)
            key = ledger.pending("final")[0]
            ledger.finish(ledger.reserve(key, "local"), result("final", 1))
            del self.conf["selected"]
            asyncio.run(study.run(self.root, self.conf, self.resume(), [FakeWorker()], {}))
        self.assertEqual(31, len(FakeWorker.calls))
        self.assertEqual([0], json.loads((self.root / "selection.json").read_text())["eligible"])
        self.assertTrue((self.root / "finished").exists())
        self.assertIn("Independent", (self.root / "report.md").read_text())
