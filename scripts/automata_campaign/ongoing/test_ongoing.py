"""Small ledger regressions for paused and resumed campaigns. No games or network are needed."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ongoing


class ResearchLedgerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.db = ongoing.connect(self.home)
        self.addCleanup(self.db.close)
        self.setup = dict(
            count=4,
            map="standard",
            drawThree=False,
            deckModification=False,
            initialCard="any",
            immediateMasterArtDiscard=False,
            rebuiltMarkerBonus="exclude",
        )
        self.policies = {ongoing.wire(self.setup): {"version": "released-for-this-setting"}}

    def propose(self, threshold=33, priority=1):
        rule = {"family": "card-cash-reserve", "threshold": threshold}
        ongoing.submit(
            self.db,
            rule,
            self.setup,
            "Retain cash before drawing a card",
            set(self.policies),
            priority,
        )

    def discovery(self):
        self.propose()
        return ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies)

    def test_retry_resumes_reserved_world_and_new_index_rejects_collision(self):
        bank = self.discovery()
        with patch("ongoing.secrets.randbelow", side_effect=[13, 13, 44]):
            reserved = ongoing.reserve_seed(self.db, bank["id"], 0)
            restarted = ongoing.reserve_seed(self.db, bank["id"], 0)
            next_world = ongoing.reserve_seed(self.db, bank["id"], 1)
        self.assertEqual(restarted, reserved)
        self.assertEqual(next_world - reserved, 31)

    def test_operator_proposal_runs_before_unstarted_builtins(self):
        ongoing.initial(self.db, set(self.policies))
        bank = self.discovery()
        self.assertEqual(json.loads(bank["rule"])["threshold"], 33)
        self.assertEqual(bank["version"], "released-for-this-setting")

    def test_out_of_scope_proposal_is_skipped_after_new_release(self):
        self.discovery()
        self.assertIsNone(ongoing.choose_trial(self.db, "different-release", "new-runtime", {}))

    def test_replication_uses_discovery_runtime_protocol_and_new_worlds(self):
        discovery = self.discovery()
        seed = ongoing.reserve_seed(self.db, discovery["id"], 0)
        with self.db:
            self.db.execute(
                "UPDATE trials SET closed=1, verdict='advance' WHERE id=?", (discovery["id"],)
            )
        with patch.dict(ongoing.PROTOCOL, {"gain": 0.61, "replication_pairs": 48}):
            replication = ongoing.choose_trial(self.db, "release-one", "new-runtime", self.policies)
        spec = self.db.execute(
            "SELECT specification FROM protocols WHERE trial=?", (replication["id"],)
        ).fetchone()[0]
        self.assertEqual(replication["stage"], "replication")
        self.assertEqual(replication["runtime"], discovery["runtime"])
        self.assertEqual(replication["goal"], 1680)
        self.assertEqual(json.loads(spec)["gain"], 0.01)
        self.assertNotEqual(ongoing.reserve_seed(self.db, replication["id"], 0), seed)

    def test_partial_bank_cannot_publish_outcomes(self):
        bank = self.discovery()
        with self.assertRaisesRegex(ValueError, "Full fixed paired bank"):
            ongoing.close_trial(self.db, bank)
        summary = ongoing.report(self.home)
        self.assertIn("0/240 paired deals", summary)
        self.assertNotIn("percentage points", summary)


if __name__ == "__main__":
    unittest.main()
