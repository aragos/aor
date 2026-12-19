"""Offline pilot schedule, receipt and resumption contracts."""
import asyncio
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import pilot, protocol
else:
    import pilot
    import protocol


def config():
    reference = dict(protocol.ORIGINAL, count=4, activeVersion="aor-hard-2026-12-07-1")
    held = dict(reference, map="standard", drawThree=True, activeVersion="aor-hard-2026-12-02-1")
    return dict(namespace="test", settings=protocol.settings([reference, held]))


class ProtocolTest(unittest.TestCase):
    def test_stage_sizes_leave_reserve(self):
        self.assertEqual(942592, sum(protocol.COST[s] * sum(n.values())
                                     for s, n in protocol.BANKS.items()))

    def test_complete_seat_rotations_for_each_target(self):
        assignments = [protocol.request(config(), "B", "train", i) for i in range(32)]
        self.assertEqual(32, len({(a["targetTurn"], a["seat"]) for a in assignments}))

    def test_separate_training_and_tuning_streams(self):
        jobs = [protocol.request(config(), "B", group, 8) for group in ("train", "tune")]
        self.assertEqual(12, len({s for j in jobs for s in (j["seed"], j["sampleSeed"], *j["futures"])}))

    def test_unseen_setup_uses_its_own_hard_controller(self):
        job = protocol.request(config(), "C", "joint", 0, dict(weights={}, threshold=1))
        self.assertEqual(("standard", True, []), (job["map"], job["drawThree"], job["adopters"]))

    def test_incomplete_bank_rejected(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            protocol.validate(dict(stage="A"), dict(arms={}))

    def test_held_out_pair_rejected(self):
        options = [dict(command="buy-advance " + letter) for letter in "EV"]
        with self.assertRaisesRegex(ValueError, "Reserved"):
            protocol.validate(dict(stage="B", targetTurn=1), dict(turn=2, options=options))


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.ledger = pilot.Ledger(self.db, "reference")

    def test_interruption_preserves_spend_and_retries_same_deal(self):
        key = ("B", "train", 0)
        self.ledger.reserve(key, "remote")
        resumed = pilot.Ledger(self.db, "reference")
        self.assertEqual((17, key), (resumed.spent, resumed.pending("B")[0]))

    def test_missed_purchase_charges_only_the_prefix(self):
        attempt = self.ledger.reserve(("B", "train", 0), "local")
        self.ledger.finish(attempt, dict(executions=1, options=[]))
        self.assertEqual((1, ("B", "train", 1)), (self.ledger.spent, self.ledger.pending("B")[0]))

    def test_double_close_rejected(self):
        attempt = self.ledger.reserve(("A", "original", 0), "local")
        self.ledger.finish(attempt, dict(executions=4))
        with self.assertRaisesRegex(ValueError, "already"):
            self.ledger.finish(attempt, dict(executions=4))

    def test_ledger_cannot_be_rebound(self):
        with self.assertRaisesRegex(ValueError, "different"):
            pilot.Ledger(self.db, "changed")

    def test_deadline_survives_restart(self):
        with patch.object(pilot.time, "time", return_value=self.ledger.deadline + 1):
            with self.assertRaises(pilot.Stop):
                pilot.Ledger(self.db, "reference").reserve(("A", "original", 0), "local")

    def test_block_over_budget_rejected(self):
        self.ledger.spent = protocol.LIMIT - 16
        with self.assertRaises(pilot.Stop):
            self.ledger.reserve(("B", "train", 0), "local")

    def test_early_fit_rejected(self):
        with self.assertRaisesRegex(ValueError, "training bank"):
            self.ledger.model()

    def test_small_run_recovers_remote_gap_and_finishes_all_stages(self):
        class FakeWorker:
            def __init__(self, name, command):
                self.name = name

            async def play(self, job):
                if self.name == "remote":
                    raise ConnectionError("test outage")
                await asyncio.sleep(0)
                stage = job["stage"]
                if stage == "B":
                    return dict(executions=1, options=[])
                arm = dict(win=0, opportunities=2, switches=0)
                return dict(arms={a: arm for a in protocol.ARMS[stage]}, executions=protocol.COST[stage])

            async def close(self):
                pass

        mini = {s: {g: 2 for g in groups} for s, groups in protocol.BANKS.items()}
        with tempfile.TemporaryDirectory() as out, patch.object(pilot, "BANKS", mini), \
                patch.object(pilot, "Worker", FakeWorker), \
                patch.object(pilot, "commands", return_value=[("local", []), ("remote", [])]):
            root = Path(out)
            pilot.save(root / "manifest.json", config())
            pilot.save(root / "verified.json", dict(manifest=pilot.digest(root / "manifest.json"),
                                                    machines=["local", "remote"]))
            asyncio.run(pilot.run(root, config(), self.ledger, 1, 1))
            self.assertEqual("complete", json.loads((root / "status.json").read_text())["state"])
            self.assertIn("Pilot screen missed", (root / "report.md").read_text())


if __name__ == "__main__":
    unittest.main()
