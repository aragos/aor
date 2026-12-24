"""Regression checks for closed-study eligibility and allocation of independent deals."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import freeze
import streams


class SeedTest(unittest.TestCase):
    def setUp(self):
        self.params = dict(offset=0x3B580D8C932E, stride=0x7C8CCC29BA19, mix=0x92D96B96B143)
        self.config = dict(streams=self.params)

    def test_effective_java_seeds_are_unique_in_a_block(self):
        assigned = {streams.seed(self.config, i) for i in range(1024)}
        self.assertEqual(1024, len(assigned))
        self.assertTrue(all(0 <= s < (1 << 48) for s in assigned))

    def test_exclusions_cover_the_entire_reserved_range(self):
        for idx in (0, 1045, 5_200_024, 11_999_999):
            with self.subTest(index=idx):
                prior = streams.seed(self.config, idx) + (1 << 48)
                self.assertTrue(streams._overlaps(self.params, [prior]))

    def test_collision_discards_the_permutation_before_dispatch(self):
        with patch.object(streams.secrets, "randbits", side_effect=[0, 1, 1, 1, 1, 1]):
            chosen = streams.allocate(iter([0]))
        self.assertEqual(1, chosen["offset"])
        self.assertFalse(streams._overlaps(chosen, [0]))

    def test_retries_recheck_all_reservations_including_unused_last_deals(self):
        # Small identity permutations reserve 2..5 and 10..13. After each collision
        # the next candidate must pass both checks and the explicit exclusion.
        previous = (dict(offset=start, stride=1, mix=1, capacity=4) for start in (2, 10))
        attempts = [13, 1, 1, 5, 1, 1, 17, 1, 1, 18, 1, 1]
        with patch.object(streams, "CAPACITY", 4), \
                patch.object(streams.secrets, "randbits", side_effect=attempts):
            chosen = streams.allocate([17], previous)
        self.assertEqual(18, chosen["offset"])

    def test_incompatible_reservations_are_rejected_before_sampling(self):
        previous = dict(self.params, capacity=streams.CAPACITY)
        for change in (dict(capacity=0), dict(stride=12), dict(mix=False),
                       dict(offset=streams.SPACE)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "reservation"):
                streams.allocate([], [dict(previous, **change)])

    def test_absolute_index_must_be_inside_the_budget(self):
        for idx in (-1, 12_000_000):
            with self.subTest(index=idx), self.assertRaises(ValueError):
                streams.seed(self.config, idx)

    def test_adaptive_final_streams_include_unused_mask_sizes(self):
        # The largest final needn't use the largest surviving setup count.
        counts = [3, 5, 6] + [4] * 7
        study = dict(cells=[dict(count=n) for n in counts], namespace="example")
        audit = freeze.design.check_streams(study, [])
        seeds = set(freeze.study_streams(dict(study, audit=audit)))
        self.assertEqual(audit["streams"], len(seeds))
        for length in range(1, 8):
            for group, size in freeze.design.finals({4: range(length)}).items():
                self.assertIn(freeze.design.seed("example", group, size - 1), seeds)


def final_rows():
    for count in (3, 4):
        for roster in freeze.design.ROSTERS:
            fail = count == 3 and roster == "mixed"
            for index in range(20):
                for seat in range(count):
                    arms = dict(hard=dict(win=int(fail)), learner=dict(win=int(index % 3 > 0)))
                    yield dict(cell=count, seat=seat, count=count, roster=roster,
                               withheld=False, result=dict(arms=arms))


class PrerequisiteTest(unittest.TestCase):
    def protocol(self):
        return {"hashes": {f"runtime/{name}": freeze.digest(freeze.PURCHASE / name)
                           for name in ("qualification.py", "study_design.py", "pilot.py")}}

    def test_original_verified_coordinator_is_read_compatible(self):
        study = self.protocol()
        study["hashes"]["runtime/pilot.py"] = freeze.DECEMBER_COORDINATOR
        freeze.check_protocol(study)

    def test_unknown_coordinator_still_rejected(self):
        study = self.protocol()
        study["hashes"]["runtime/pilot.py"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "pilot.py"):
            freeze.check_protocol(study)

    def test_historical_compatibility_cannot_override_evaluation_hash(self):
        study = self.protocol()
        study["hashes"]["runtime/qualification.py"] = freeze.DECEMBER_COORDINATOR
        with self.assertRaisesRegex(ValueError, "qualification.py"):
            freeze.check_protocol(study)

    def test_prior_mask_requires_all_four_rosters_but_no_transfer_claim(self):
        selected = {3: [3], 4: [4], 5: [], 6: []}
        self.assertEqual([4], freeze.passed_cells(final_rows(), selected))

    def test_missing_count_does_not_silently_change_the_mask(self):
        rows = (row for row in final_rows() if row["count"] == 4)
        with self.assertRaisesRegex(ValueError, "locked player counts"):
            freeze.passed_cells(rows, {3: [3], 4: [4]})

    def test_open_study_is_rejected_before_any_outcome_read(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(freeze, "read") as read:
            with self.assertRaisesRegex(ValueError, "successful completion"):
                freeze.prior_eligible(Path(tmp), {}, "test")
            read.assert_not_called()

    def test_changed_controller_input_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp) / "runtime"
            runtime.mkdir()
            (runtime / "routed.json").write_text("[]")
            study = dict(cells=[], hashes={"runtime/routed.json": "original"})
            with self.assertRaisesRegex(ValueError, "reference changed"):
                freeze.compatible(study, runtime, [])

    def test_repeated_receipt_cannot_stand_in_for_a_missing_deal(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript("""
                CREATE TABLE run(manifest TEXT);
                INSERT INTO run VALUES('test');
                CREATE TABLE attempts(stage TEXT,cohort TEXT,idx INTEGER,finished INTEGER);
                INSERT INTO attempts VALUES('risk','r',0,1),('risk','r',0,1),('risk','r',2,1);
            """)
            with self.assertRaisesRegex(ValueError, "repeating completed"):
                freeze._Receipts(db, "test", {"risk": {"r": 3}})

    def test_recomputed_report_matches_read_only_prior_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cells = [dict(map="standard", drawThree=False, count=4)]
            risk = {"risk-4-incumbent": 40}
            final = {f"final-4-{r}": 40 for r in freeze.design.ROSTERS}
            plan = dict(risk=risk, final=final)
            study = dict(cells=cells, all={4: [0]}, selected={4: [0]})
            with sqlite3.connect(root / "ledger.sqlite3") as db:
                ledger = freeze.pilot.Ledger(db, "test", banks=plan, costs=freeze.design.COST)
                for stage in plan:
                    for key in ledger.pending(stage):
                        arms = dict(hard=dict(win=0), learner=dict(win=int(key[2] // 4 % 2)))
                        ledger.finish(ledger.reserve(key, "local"), dict(executions=2, arms=arms))
                report = freeze.qualification.report(lambda: freeze.design.rows(ledger, study))
                (root / "report.md").write_text(report)
                (root / "status.json").write_text(json.dumps(ledger.status("complete")))
            (root / "selection.json").write_text(json.dumps(
                dict(manifest="test", eligible=[0], sizes=final)))
            (root / "finished").touch()
            with patch.object(freeze.design, "first_banks", return_value={"risk": risk}), \
                    patch.object(freeze.design, "finals", return_value=final):
                self.assertEqual([0], freeze.prior_eligible(root, study, "test"))


if __name__ == "__main__":
    unittest.main()
