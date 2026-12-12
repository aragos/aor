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

    def closed_lead(self):
        trial = self.discovery()
        stats = dict(gain_pp=2.1, pairs=1680, actual_interventions=820)
        with self.db:
            self.db.execute(
                """UPDATE trials SET stage='replication',closed=10,stats=?,verdict='qualification-lead'
                   WHERE id=?""", (json.dumps(stats), trial["id"]),
            )
        return trial["id"]

    def test_email_keeps_old_qualified_lead_ahead_of_recent_retirements(self):
        lead = self.closed_lead()
        for threshold in range(40, 49):
            self.propose(threshold)
            trial = ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies)
            stats = dict(gain_pp=-2, pairs=240, actual_interventions=120)
            with self.db:
                self.db.execute(
                    "UPDATE trials SET closed=?,verdict='retire',stats=? WHERE id=?",
                    (threshold, json.dumps(stats), trial["id"]),
                )
        with patch.object(ongoing.time, "time", return_value=50):
            ongoing.record_qualification(self.db, lead, "qualified", "private/evidence.md",
                                         "First-place share rose on 2,400 fresh deals.",
                                         "Verify the browser resume control.")
        report = ongoing.report(self.home, 51, prose=True)
        self.assertTrue(report.startswith("Outcome\nPassed independent qualification. Release is pending."))
        self.assertIn("2,400 fresh deals.", report)
        self.assertEqual(report.count("This version was retired."), 1)
        self.assertIn("Next step\nVerify the browser resume control.", report)
        self.assertNotIn("private/evidence.md", report)

    def test_backfilled_email_uses_only_status_and_notes_at_its_cutoff(self):
        lead = self.closed_lead()
        with patch.object(ongoing.time, "time", return_value=20):
            ongoing.record_qualification(self.db, lead, "qualifying", "study.json")
        with patch.object(ongoing.time, "time", return_value=30):
            ongoing.record_qualification(self.db, lead, "qualified", "result.md",
                                         "Passed on fresh deals.", "Request release approval.")
        report = ongoing.report(self.home, 25, prose=True)
        self.assertIn("Independent qualification is underway.", report)
        self.assertIn("Finish the independent test", report)
        self.assertNotIn("Request release approval.", report)

    def test_released_candidate_replaces_pending_release_note(self):
        lead = self.closed_lead()
        ongoing.record_qualification(self.db, lead, "qualified", "result.md",
                                     "Passed on fresh deals.", "Request release approval.")
        ongoing.record_qualification(self.db, lead, "released", "deployment-receipt")
        report = ongoing.report(self.home, prose=True)
        self.assertIn("Released for the tested setup.", report)
        self.assertNotIn("Request release approval.", report)

    def test_historical_ledger_can_render_without_report_notes_table(self):
        self.closed_lead()
        self.db.execute("DROP TABLE qualification_notes")
        report = ongoing.report(self.home, prose=True)
        self.assertIn("Formal testing is pending.", report)
        self.assertIn("earlier replication", report)

    def test_newer_discovery_leads_reports_after_a_completed_release_window(self):
        lead = self.closed_lead()
        with patch.object(ongoing.time, "time", return_value=20):
            ongoing.record_qualification(self.db, lead, "released", "live-deploy")
        self.propose(41)
        trial = ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies)
        stats = dict(gain_pp=-2, pairs=240, actual_interventions=120)
        with self.db:
            self.db.execute("UPDATE trials SET closed=60000,verdict='retire',stats=? WHERE id=?",
                            (json.dumps(stats), trial["id"]))
        report = ongoing.report(self.home, 60001, prose=True)
        self.assertIn("lowered the first-place share by 2.00 percentage points", report)
        self.assertNotIn("Released for the tested setup", report)

    def test_supply_window_includes_wait_already_underway_and_excludes_future_events(self):
        with self.db:
            self.db.executemany("INSERT INTO events VALUES(?,?,'release')",
                                [(1, "awaiting-new-hypothesis"), (160, "running"),
                                 (370, "awaiting-new-hypothesis"), (490, "running")])
        result = ongoing.supply_report(self.db, 400, 300)
        self.assertIn("5 observed minutes", result)
        self.assertIn("1.5 minutes waiting for candidates (30%)", result)

    def test_supply_window_begins_at_first_observed_worker_state(self):
        with self.db:
            self.db.execute("INSERT INTO events VALUES(200,'running','release')")
        result = ongoing.supply_report(self.db, 320, 300)
        self.assertIn("2 observed minutes", result)
        self.assertIn("0.0 minutes waiting for candidates (0%)", result)

    def test_market_access_comparison_uses_only_observed_matching_targets(self):
        rule = {"family": "after-tied-rival", "threshold": 1}
        ongoing.submit(self.db, rule, self.setup, "Compare the same market", set(self.policies))
        trial = ongoing.choose_trial(self.db, "release", "runtime", self.policies, initiative=True)
        early = {"market": "Angora", "available": False}
        late = {"market": "Angora", "available": True}
        receipts = [{}, {"marketAccess": {"control": early, "candidate": late}},
                    {"marketAccess": {"control": early, "candidate": dict(late, market="Paris")}}]
        with self.db:
            self.db.executemany("INSERT INTO pairs VALUES(?,?,?,?,?)",
                                [(trial["id"], i, i, 30, json.dumps(row)) for i, row in enumerate(receipts)])
        comparison = ongoing.market_access_result(self.db, trial)
        self.assertIn("1 of 1 observed deals with the new rule and 0 of 1", comparison)

    def test_repeated_qualification_note_is_idempotent(self):
        lead = self.closed_lead()
        for _ in range(2):
            ongoing.record_qualification(self.db, lead, "qualifying", "study.json",
                                         "Ten pairs completed.", "Finish the independent deals.")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM dispositions").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM qualification_notes").fetchone()[0], 1)

    def test_prescreen_with_no_changed_command_opens_no_discovery(self):
        self.propose()
        pack = self.home / "runtime-one"
        manifest = {"release": "release-one", "java": "java"}
        bound = {"version": "hard", "market": False, "asset": "digest"}

        def play(_command, *, input, **kwargs):
            requests = [json.loads(line) for line in input.splitlines()]
            receipts = [dict(r, asset="digest", first=None, control=0.0, candidate=0.0,
                             controlDigest="same", candidateDigest="same") for r in requests]
            return ongoing.subprocess.CompletedProcess([], 0, "\n".join(map(json.dumps, receipts)))

        with patch.object(ongoing.subprocess, "run", side_effect=play) as arena:
            for _ in range(2):
                trial = ongoing.choose_trial(
                    self.db, "release-one", pack.name, self.policies,
                    screen=lambda p: ongoing.screen_proposal(self.db, p, pack, manifest, bound),
                )
                self.assertIsNone(trial)
        self.assertEqual(arena.call_count, 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM intentions").fetchone()[0], 0)
        screen = self.db.execute("SELECT changed,replays FROM proposal_screens").fetchone()
        self.assertEqual(screen["changed"], 0)
        self.assertEqual({r["seat"] for r in json.loads(screen["replays"])}, set(range(4)))

    def test_initiative_rule_waits_for_a_capable_pack(self):
        ongoing.submit(self.db, dict(family="after-tied-rival", threshold=1),
                       self.setup, "Move after a tied rival", set(self.policies))
        self.assertIsNone(ongoing.choose_trial(self.db, "release-one", "old", self.policies))
        trial = ongoing.choose_trial(self.db, "release-one", "new", self.policies, initiative=True)
        self.assertEqual(trial["runtime"], "new")

    def reserve_source(self, gain=2):
        source = self.discovery()
        with self.db:
            self.db.execute("UPDATE trials SET stage='replication',closed=2,stats=?,verdict='not-replicated' "
                            "WHERE id=?", (json.dumps({"gain_pp": gain}), source["id"]))
        for changes in ({"drawThree": True}, {"map": "european"}, {"drawThree": True, "initialCard": "no-crusades"}):
            self.policies[ongoing.wire(dict(self.setup, **changes))] = {"version": "hard"}
        return source

    def test_reserve_transfers_only_one_decision_relevant_option_on_an_untried_setup(self):
        source = self.reserve_source()
        for _ in range(2):
            ongoing.refill_reserve(self.db, self.home, "release-one", "runtime-one", self.policies)
        rows = self.db.execute("SELECT * FROM proposals WHERE priority=-1").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0]["setup"]), dict(self.setup, drawThree=True))
        self.assertEqual(rows[0]["rule"], source["rule"])
        self.assertIn(f"independent retest {source['id']}", rows[0]["rationale"])

    def test_negative_independent_retest_cannot_seed_the_reserve(self):
        self.reserve_source(gain=-0.25)
        added = ongoing.refill_reserve(self.db, self.home, "release-one", "runtime-one", self.policies)
        self.assertEqual(added, 0)

    def test_fresh_investigator_evidence_claims_a_waiting_identical_reserve_proposal(self):
        self.reserve_source()
        ongoing.refill_reserve(self.db, self.home, "release-one", "runtime-one", self.policies)
        reserve = self.db.execute("SELECT * FROM proposals WHERE priority=-1").fetchone()
        ongoing.submit(self.db, json.loads(reserve["rule"]), json.loads(reserve["setup"]), "New seat fork", self.policies)
        row = self.db.execute("SELECT rationale,priority FROM proposals WHERE id=?", (reserve["id"],)).fetchone()
        self.assertEqual(tuple(row), ("New seat fork", 1))

    def test_authored_discovery_gets_the_next_bank_before_an_untried_reserve_setup(self):
        self.reserve_source()
        ongoing.refill_reserve(self.db, self.home, "release-one", "runtime-one", self.policies)
        self.propose(threshold=40)
        selected = ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies)
        self.assertEqual(json.loads(selected["rule"])["threshold"], 40)

    def test_parallel_worker_uses_a_screened_bank_while_the_investigators_screen_newer_work(self):
        self.propose(threshold=30)
        self.propose(threshold=40, priority=-1)
        ready = self.db.execute("SELECT id FROM proposals WHERE priority=-1").fetchone()[0]
        with self.db:
            self.db.execute("INSERT INTO proposal_screens VALUES(?, 'release-one','runtime-one',1,2,'[]')", (ready,))
        trial = ongoing.choose_trial(self.db, "release-one", "runtime-one", self.policies, prefer_screened=True)
        self.assertEqual(trial["proposal"], ready)

    def test_reading_inventory_returns_unverified_ids_without_importing_or_running_replays(self):
        self.propose()
        pack = self.home / "runtimes/release-one/runtime-one"
        pack.mkdir(parents=True)
        (pack.parent / "active").write_text(pack.name)
        (self.home / "repository").write_text(str(self.home))
        (pack / "setups.json").write_text(json.dumps(self.policies))
        with patch.object(ongoing.runtime, "current_release", return_value="release-one"), \
                patch.object(ongoing.runtime, "manifest", return_value=(pack, {"files": {}})), \
                patch.object(ongoing, "screen_proposal") as screen, patch.object(ongoing, "import_queue") as receive:
            snapshot = ongoing.prepare_queue(self.home, inventory_only=True)
        self.assertEqual(snapshot["pending"], [1])
        self.assertEqual(snapshot["ready"], [])
        receive.assert_not_called()
        screen.assert_not_called()

    def test_prepare_queue_during_replication_keeps_only_verified_unstarted_candidates(self):
        (self.home / "schedule.json").write_text('{"parallelDiscovery":true}')
        active = self.discovery()
        with self.db:
            self.db.execute("UPDATE trials SET stage='replication' WHERE id=?", (active["id"],))
        for threshold in (41, 42):
            self.propose(threshold)
        pack = self.home / "runtimes/release-one/runtime-one"
        pack.mkdir(parents=True)
        (pack.parent / "active").write_text(pack.name)
        (self.home / "repository").write_text(str(self.home))
        site = dict(version="released-for-this-setting", market=False, asset="abc")
        (pack / "setups.json").write_text(json.dumps({ongoing.wire(self.setup): site}))
        manifest = dict(release="release-one", java="java", files={})

        def play(command, *, input, **kwargs):
            requests = [json.loads(line) for line in input.splitlines()]
            receipts = []
            for req in requests:
                changed = req["rule"]["threshold"] == 41
                first = {"ordinary": "buy-card", "candidate": "pass"} if changed else None
                receipts.append(dict(req, asset="abc", first=first, control=0, candidate=0,
                                     controlDigest="original", candidateDigest="changed" if changed else "original"))
            return ongoing.subprocess.CompletedProcess(command, 0, "\n".join(map(json.dumps, receipts)))

        with patch.object(ongoing.runtime, "current_release", return_value="release-one"), \
                patch.object(ongoing.runtime, "manifest", return_value=(pack, manifest)), \
                patch.object(ongoing.subprocess, "run", side_effect=play) as arena:
            first = ongoing.prepare_queue(self.home)
            second = ongoing.prepare_queue(self.home)
        expected = self.db.execute("SELECT id FROM proposals WHERE json_extract(rule,'$.threshold')=41").fetchone()[0]
        self.assertEqual(first["ready"], [expected])
        self.assertEqual((first["refillAt"], first["target"]), (12, 24))
        self.assertEqual(second, first)
        self.assertEqual(first["pending"], [])
        self.assertEqual(arena.call_count, 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM trials").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM intentions").fetchone()[0], 0)

    def test_concurrent_prescreens_publish_one_result_for_worker_and_investigator(self):
        self.propose()
        pack = self.home / "pack"
        manifest = dict(release="release-one", java="java")
        site = dict(version="hard", market=False, asset="abc")
        overlap = Barrier(2)

        def play(command, *, input, **kwargs):
            overlap.wait(timeout=10)
            receipts = [dict(json.loads(line), asset="abc", first={"ordinary": "buy-card", "candidate": "pass"},
                             control=0, candidate=0, controlDigest="a", candidateDigest="b")
                        for line in input.splitlines()]
            return ongoing.subprocess.CompletedProcess(command, 0, "\n".join(map(json.dumps, receipts)))

        def screen():
            with closing(ongoing.connect(self.home)) as db:
                proposal = db.execute("SELECT * FROM proposals").fetchone()
                return ongoing.screen_proposal(db, proposal, pack, manifest, site)

        with patch.object(ongoing.subprocess, "run", side_effect=play), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(screen) for _ in range(2)]
            self.assertEqual([result.result() for result in futures], [True, True])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM proposal_screens").fetchone()[0], 1)

    def test_partial_bank_cannot_publish_outcomes(self):
        bank = self.discovery()
        with self.assertRaisesRegex(ValueError, "Full fixed paired bank"):
            ongoing.close_trial(self.db, bank)
        summary = ongoing.report(self.home)
        self.assertIn("0/240 paired deals", summary)
        self.assertNotIn("percentage points", summary)


if __name__ == "__main__":
    unittest.main()
