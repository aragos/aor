"""Small ledger regressions for paused and resumed campaigns. No games or network are needed."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Barrier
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

    def test_expansion_card_proposal_waits_for_a_capable_runtime(self):
        ongoing.submit(
            self.db, {"family": "expansion-card-before-attack", "threshold": 60},
            self.setup, "Trade a risky attack for the first expansion card", set(self.policies),
        )
        self.assertIsNone(ongoing.choose_trial(self.db, "release", "old", self.policies))
        discovery = ongoing.choose_trial(
            self.db, "release", "updated", self.policies, expansion_cards=True,
        )
        self.assertEqual(discovery["runtime"], "updated")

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

    def test_recorded_game_priority_preserves_open_lower_priority_bank(self):
        earlier = self.discovery()
        self.propose(threshold=27)
        proposal = self.db.execute("SELECT max(id) FROM proposals").fetchone()[0]

        selected = ongoing.choose_trial(self.db, "release-one", "runtime-one",
                                        self.policies, priorities=(proposal,))

        self.assertEqual(selected["proposal"], proposal)
        self.assertIsNone(self.db.execute("SELECT closed FROM trials WHERE id=?", (earlier["id"],)).fetchone()[0])

    def test_agreement_discovery_requires_registered_capability(self):
        ongoing.submit(
            self.db, {"family": "payout-return-floor", "threshold": 15}, self.setup,
            "Reject poor commodity returns.", set(self.policies),
        )
        self.assertIsNone(ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies))

    def test_agreement_capability_priority_supersedes_recorded_game_proposal(self):
        recorded = self.discovery()
        ongoing.submit(
            self.db, {"family": "payout-return-floor", "threshold": 15}, self.setup,
            "Reject poor commodity returns.", set(self.policies),
        )
        self.policies[ongoing.wire(self.setup)]["agreements"] = True

        selected = ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies,
                                        priorities=(recorded["proposal"],))

        self.assertEqual(json.loads(selected["rule"])["family"], "payout-return-floor")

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

    def test_new_release_does_not_recycle_a_retired_discovery(self):
        prior = self.discovery()
        with self.db:
            self.db.execute(
                "UPDATE trials SET closed=1, verdict='retire' WHERE id=?", (prior["id"],)
            )
        self.assertIsNone(
            ongoing.choose_trial(self.db, "ui-release", "different-pack", self.policies)
        )

    def test_entirely_new_mechanism_precedes_new_strength_and_requested_retest(self):
        prior = self.discovery()
        with patch("runtime.incumbent_inputs", side_effect=["new-behavior", "old-behavior"]):
            ongoing.request_retest(
                self.db,
                self.home,
                "new-release",
                "new-pack",
                self.policies,
                prior["id"],
                "Cash now covers a different purchase",
                "reviewed rules diff",
            )
        self.propose(41, priority=9)
        ongoing.submit(
            self.db,
            {"family": "cash-card-surplus", "threshold": 22},
            self.setup,
            "Buy surplus cash cards",
            set(self.policies),
            priority=0,
        )
        first = ongoing.choose_trial(self.db, "new-release", "new-pack", self.policies)
        self.assertEqual(json.loads(first["rule"])["family"], "cash-card-surplus")
        with self.db:
            self.db.execute(
                "UPDATE trials SET closed=1, verdict='retire' WHERE id=?", (first["id"],)
            )
        second = ongoing.choose_trial(self.db, "new-release", "new-pack", self.policies)
        self.assertEqual(json.loads(second["rule"])["threshold"], 41)
        with self.db:
            self.db.execute(
                "UPDATE trials SET closed=1, verdict='retire' WHERE id=?", (second["id"],)
            )
        retest = ongoing.choose_trial(self.db, "new-release", "new-pack", self.policies)
        self.assertEqual(retest["proposal"], prior["proposal"])
        self.assertEqual(retest["runtime"], "new-pack")

    def test_matching_behavioral_inputs_block_even_an_explicit_retest(self):
        def pack(release):
            root = self.home / "runtimes" / release
            settings = {
                ongoing.wire(self.setup): {
                    "version": "same-release-policy",
                    "market": False,
                    "asset": "checkpoint",
                }
            }
            raw = json.dumps(settings).encode()
            manifest = {
                "release": release,
                "files": {
                    "lib/core.jar": "same-core",
                    "classes/ResearchPair.class": "same-code",
                    "setups.json": hashlib.sha256(raw).hexdigest(),
                    "parity.json": release + "-proof",
                },
            }
            serialized = json.dumps(manifest).encode()
            identity = hashlib.sha256(serialized).hexdigest()
            dest = root / identity
            dest.mkdir(parents=True)
            (dest / "setups.json").write_bytes(raw)
            (dest / "manifest.json").write_bytes(serialized)
            return identity

        old = pack("original")
        newer = pack("ui-release")
        self.propose()
        prior = ongoing.choose_trial(self.db, "original", old, self.policies)
        with self.assertRaisesRegex(ValueError, "already been attempted"):
            ongoing.request_retest(
                self.db,
                self.home,
                "ui-release",
                newer,
                self.policies,
                prior["id"],
                "Possible change",
                "release notes",
            )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM retests").fetchone()[0], 0)

    def test_checkpoints_resume_the_same_qualification_study(self):
        lead = self.discovery()
        with self.db:
            self.db.execute(
                "UPDATE trials SET verdict='qualification-lead',closed=1 WHERE id=?", (lead["id"],)
            )
        for _ in range(2):
            ongoing.record_qualification(
                self.db, lead["id"], "qualifying", "closed-worlds/v1/manifest.json"
            )
        with self.assertRaisesRegex(ValueError, "Resume or review closed-worlds/v1/manifest.json"):
            ongoing.record_qualification(
                self.db, lead["id"], "qualifying", "duplicated/worlds.json"
            )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM dispositions").fetchone()[0], 1)

    def test_concurrent_qualification_claims_share_one_study(self):
        lead = self.discovery()
        with self.db:
            self.db.execute(
                "UPDATE trials SET verdict='qualification-lead',closed=1 WHERE id=?", (lead["id"],)
            )
        ready = Barrier(2)

        def claim(study):
            with closing(ongoing.connect(self.home)) as connection:
                ready.wait(timeout=10)
                try:
                    ongoing.record_qualification(connection, lead["id"], "qualifying", study)
                except ValueError as error:
                    return str(error)
                return "claimed"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, ("first/manifest.json", "second/manifest.json")))
        self.assertEqual(results.count("claimed"), 1)
        winner = self.db.execute("SELECT evidence FROM dispositions").fetchone()[0]
        self.assertTrue(any(winner in message for message in results if message != "claimed"))

    def test_partial_bank_cannot_publish_outcomes(self):
        bank = self.discovery()
        with self.assertRaisesRegex(ValueError, "Full fixed paired bank"):
            ongoing.close_trial(self.db, bank)
        summary = ongoing.report(self.home)
        self.assertIn("0/240 paired deals", summary)
        self.assertNotIn("percentage points", summary)


if __name__ == "__main__":
    unittest.main()
