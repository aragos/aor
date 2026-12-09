import json
import sqlite3
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from bundle import save, sha
from campaign import Ledger, reserve_wave
from playtest import assign, export, outcome, release_pair
from race import Batch, COUNTS, Evidence, SETUPS, STAGES, gate, rosters, seed_for


class DealTest(unittest.TestCase):
    def test_fresh_worlds_across_stages_waves_and_rehearsals(self):
        excluded = [seed_for(1, "screen", 4, "script", 0, [], False)]
        seeds = [seed_for(w, s, n, r, i, excluded, pilot) for w in (1, 2) for s in STAGES
                 for n in COUNTS for r in rosters(n) for i in range(64) for pilot in (False, True)]
        self.assertEqual(len(seeds), len(set(seeds)))
        self.assertTrue(set(seeds).isdisjoint(excluded))

    def test_every_trace_participant_visits_every_setup_and_focal_seat(self):
        for count in COUNTS:
            people = 2 if count < 6 else 3
            plan = dict(wave=1, excludedSeeds=[], schedules={str(count): [[[p]] for p in range(people)]})
            total = SETUPS[count] * count * people
            batch = Batch("confirm", count, "bid", "trace", 0, total)
            cells = {(d["setup"], d["seat"], d["bids"][0]) for d in batch.request(plan, False)["deals"]}
            self.assertEqual(total, len(cells))


def paired_results(guard):
    data = defaultdict(Evidence)
    for roster in rosters(6):
        batch = Batch("sealed", 6, "bid", roster, 0, 8)
        control, candidate = (1, 0) if roster in ("script", "trace") else (0, guard)
        data[batch.bank].extend(batch, [(i, control, candidate) for i in range(8)])
    return data


class GateTest(unittest.TestCase):
    def test_lower_proxy_win_share_counts_as_an_improvement(self):
        result = gate("sealed", 6, ["bid"], paired_results(0), 1, False)
        self.assertTrue(result["eligibleForHumanPlaytest"])
        self.assertEqual(1, result["metrics"]["bid"]["humanStyle"]["gain"])

    def test_previous_six_player_finalist_can_block_promotion(self):
        data = paired_results(0)
        b = Batch("sealed", 6, "bid", "prior", 0, 8)
        data[b.bank] = Evidence()
        data[b.bank].extend(b, [(i, 1, 0) for i in range(8)])
        self.assertFalse(gate("sealed", 6, ["bid"], data, 1, False)["eligibleForHumanPlaytest"])

    def test_rehearsal_never_qualifies(self):
        self.assertFalse(gate("sealed", 6, ["bid"], paired_results(1), 1, True)["eligibleForHumanPlaytest"])


class RecoveryTest(unittest.TestCase):
    def test_resume_preserves_completed_deals_and_reissues_uncredited_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            book = Ledger(path, "frozen", {"wave": 1}, True)
            first = book.available(set())
            pending = book.available({first.key})
            book.credit(first, "mac", [[1, 0, 1], [2, 1, 0]], 1.0, 4)
            book.db.close()
            resumed = Ledger(path, "frozen", {"wave": 1}, True)
            self.assertEqual(pending, resumed.available(set()))
            self.assertEqual(2, resumed.worker_pairs["mac"])
            resumed.db.close()

    def test_new_bundle_cannot_reopen_used_wave(self):
        with tempfile.TemporaryDirectory() as tmp:
            reserve_wave(Path(tmp), 1, "first")
            reserve_wave(Path(tmp), 1, "first")
            with self.assertRaisesRegex(ValueError, "fresh wave"):
                reserve_wave(Path(tmp), 1, "different")

    def test_second_candidate_reuses_only_matching_paired_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = dict(wave=1, excludedSeeds=[], schedules={"4": [[[16]]]})
            book = Ledger(Path(tmp), "frozen", plan, True)
            first = Batch("screen", 4, "bid", "trace", 0, 2)
            worlds = book.request(first)["deals"]
            book.credit(first, "callisto", [[d["seed"], 0, 1] for d in worlds], 1.0, 4)
            other = Batch("screen", 4, "bid-cards", "trace", 0, 2)
            self.assertEqual([0, 0], [d["control"] for d in book.request(other)["deals"]])
            fresh = Batch("confirm", 4, "bid", "trace", 0, 2)
            self.assertTrue(all("control" not in d for d in book.request(fresh)["deals"]))
            book.db.close()


class HumanPlaytestTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "live").mkdir()
        (self.root / "bundle/assets").mkdir(parents=True)
        (self.root / "bundle/assets/4-bid.json").write_bytes(b"candidate")
        self.plan = {"releasePolicy": "release", "release": "revision"}
        record = {"confirm": {"sealedRegistration": {"releaseSha256": "base", "candidateSha256": sha(b"candidate")}},
                  "sealed": {"eligibleForHumanPlaytest": True, "candidate": "bid"}}
        self.status = {"rehearsal": False, "bundle": "id", "counts": {"4": {"decisions": record}}}
        save(self.root / "live/status.json", self.status)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE enrollment(game PRIMARY KEY,participant,count,bundle,arm,policy,asset,"
                        "status DEFAULT 'open',humanShare)")

    def test_assignment_is_balanced_within_player_and_pinned_on_retry(self):
        def enroll(table):
            return assign(self.db, self.root, "id", self.plan, table, "tester", 4)
        first = enroll("one")
        second = enroll("two")
        self.assertNotEqual(first, second)
        self.assertEqual(first, enroll("one"))

    def test_outcome_must_match_controller_on_table(self):
        assign(self.db, self.root, "id", self.plan, "one", "tester", 4)
        with self.assertRaisesRegex(ValueError, "observed controller"):
            outcome(self.db, "one", "unrelated", 0)

    def test_rehearsal_cannot_open_enrollment(self):
        save(self.root / "live/status.json", dict(self.status, rehearsal=True))
        with self.assertRaisesRegex(ValueError, "no qualified"):
            release_pair(self.root, "id", self.plan, 4)

    def test_playtest_export_is_the_registered_candidate(self):
        destination = self.root / "exported"
        export(self.root, "id", self.plan, 4, destination)
        registration = json.loads((destination / "registration.json").read_bytes())
        self.assertEqual(registration["sha256"], sha((destination / registration["asset"]).read_bytes()))
        marker = destination / "server/src/main/resources/automata-playtests" / (registration["policyVersion"] + ".json")
        self.assertEqual(registration["sha256"], json.loads(marker.read_bytes())["sha256"])
