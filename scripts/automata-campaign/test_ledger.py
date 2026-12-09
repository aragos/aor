"""Regression checks for fresh-deal reservation and restart accounting."""

from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from first_block import bank
from ledger import Ledger, REPETITION_LIMIT, world_key, world_seed
from worker import execute, identity


class CampaignLedgerTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "campaign.sqlite"
        self.ledger = Ledger(self.path)

    def test_reservations_do_not_reuse_historical_or_concurrent_deals(self):
        self.ledger.import_history("league", [{"first": 0, "repeats": 12}])
        self.ledger.import_history("transfer", [{"first": 32, "repeats": 12}])
        with ThreadPoolExecutor(max_workers=2) as executor:
            positions = list(executor.map(
                lambda name: self.ledger.reserve(name, 12, {"bundle": "test"}), ["screen", "confirm"]
            ))
        self.assertEqual(sorted(positions), [12, 44])

    def test_a_resumed_bank_cannot_change_its_frozen_comparison(self):
        self.ledger.reserve("confirm", 32, {"control": "release"})
        with self.assertRaisesRegex(ValueError, "immutable"):
            Ledger(self.path).reserve("confirm", 32, {"control": "older"})

    def test_restore_lost_acknowledgement_once_without_refunding_failed_attempt(self):
        job = {"final": False, "first": 12}
        self.ledger.charge(job, "mac", 20, 0)
        attempt = self.ledger.charge(job, "callisto", 20, 0)

        restored = Ledger(self.path)
        restored.credit(job, attempt, b"receipt", 12)
        restored.credit(job, attempt, b"receipt", 12)

        self.assertEqual(restored.lookup(job)[0], b"receipt")
        self.assertEqual(restored.status()["chargedGames"], 32)
        self.assertEqual(restored.status()["creditedGames"], 12)

    def test_reserving_pilot_deals_does_not_start_the_campaign_clock(self):
        self.ledger.reserve("pilot", 12, {"bundle": "test"})
        self.assertIsNone(self.ledger.status()["startedAt"])

    def test_campaign_clock_survives_restart(self):
        self.ledger.start("test", 100)
        self.assertEqual(Ledger(self.path).start("test", 200), 100)

    def test_exhausted_deal_domain_cannot_wrap(self):
        self.ledger.import_history("full", [{"first": 0, "repeats": REPETITION_LIMIT}])
        with self.assertRaisesRegex(ValueError, "exhausted"):
            self.ledger.reserve("fresh", 1, {})

    def test_paired_bank_retries_on_the_other_host_without_refunding_unresolved_work(self):
        payload = gzip.compress(b'{"rows":[{}]}')
        layout = Mock()
        layout.expected.return_value = [1, 2]
        layout.validate.return_value = 2
        job = {"until": int(time.time()) + 60, "final": False}

        with patch("first_block.recover", return_value=None), patch(
            "first_block.run_worker", side_effect=[OSError("Disk reserve"), payload]
        ) as worker:
            rows = bank(None, self.ledger, layout, job, first=12, repeats=1)

        self.assertEqual(rows, [{}])
        self.assertEqual([call.args[-1] for call in worker.call_args_list], ["mac", "callisto"])
        self.assertEqual(self.ledger.status()["chargedGames"], 6)
        self.assertEqual(self.ledger.status()["creditedGames"], 2)

    def test_worker_rejects_disk_exhaustion_before_running_the_evaluator(self):
        root = self.path.parent
        bundle = root / "bundle"
        bundle.mkdir()
        (bundle / "manifest.json").write_text("{}")
        with patch("worker.shutil.disk_usage") as disk, patch("worker.subprocess.run") as java:
            disk.return_value.free = 0
            with self.assertRaisesRegex(OSError, "disk reserve"):
                execute(root, {"bundle": identity({})}, "mac")
            java.assert_not_called()

    def test_seed_mapping_recovers_the_key_at_both_domain_edges(self):
        keys = [0, 1, 511, REPETITION_LIMIT * 512, 2 * REPETITION_LIMIT * 512 - 1]
        self.assertEqual([world_key(world_seed(key)) for key in keys], keys)
        self.assertTrue(all(world_seed(key) < 0 for key in keys))


if __name__ == "__main__":
    unittest.main()
