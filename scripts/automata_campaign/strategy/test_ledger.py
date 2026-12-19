"""Small, isolated campaign databases for interruption and allocation tests."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import ledger
else:
    import ledger


LIMITS = dict(discovery=6, final=8, retry=6)
PLAN = dict(size=2, cost=3, arms=["hard", "fast", "deep"])
RESULT = dict(executions=3, outcomes={"hard": 0, "fast": 0.5, "deep": 1})


class LedgerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "campaign.sqlite3"
        self.run = self.open()

    def open(self, manifest="fixture", limits=LIMITS, duration=60):
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        return ledger.Ledger(db, manifest, limits, duration)

    def complete(self):
        self.run.register("purchase", "discovery", PLAN)
        for idx in self.run.pending("purchase"):
            self.run.finish(self.run.reserve("purchase", idx, "local"), RESULT)

    def test_preparing_or_registering_does_not_start_the_clock(self):
        self.run.register("purchase", "discovery", PLAN)
        self.assertIsNone(self.open().deadline)

    def test_first_dispatch_fixes_deadline_across_restart(self):
        self.run.register("purchase", "discovery", PLAN)
        with patch.object(ledger.time, "time", return_value=101):
            self.run.reserve("purchase", 0, "local")
        resumed = self.open()
        self.assertEqual((101, 161), (resumed.started, resumed.deadline))

    def test_expired_run_refuses_new_attempts(self):
        self.run.register("purchase", "discovery", PLAN)
        self.run.reserve("purchase", 1, "local")
        with patch.object(ledger.time, "time", return_value=self.run.deadline):
            with self.assertRaisesRegex(ledger.Stop, "deadline"):
                self.open().reserve("purchase", 0, "remote")

    def test_late_receipt_is_not_accepted(self):
        self.run.register("purchase", "discovery", PLAN)
        handle = self.run.reserve("purchase", 0, "local")
        with patch.object(ledger.time, "time", return_value=self.run.deadline):
            with self.assertRaisesRegex(ledger.Stop, "deadline"):
                self.run.finish(handle, RESULT)

    def test_manifest_and_budget_are_pinned(self):
        for change in [dict(manifest="other"), dict(limits=dict(LIMITS, retry=9)),
                       dict(duration=61)]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Cannot change"):
                self.open(**change)

    def test_foreign_study_database_rejected_before_schema_changes(self):
        study = sqlite3.connect(":memory:")
        self.addCleanup(study.close)
        study.execute("CREATE TABLE attempts(stage TEXT, cohort TEXT)")
        with self.assertRaisesRegex(ValueError, "strategy campaign"):
            ledger.Ledger(study, "wrong-database", LIMITS, 100)
        tables = study.execute("SELECT name FROM sqlite_master").fetchall()
        self.assertEqual([("attempts",)], tables)

    def test_bank_content_pinned_before_dispatch(self):
        self.run.register("purchase", "discovery", PLAN)
        for change in [dict(arms=["same", "size", "different"]), dict(cost=2), dict(size=1)]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "changed"):
                self.open().register("purchase", "discovery", dict(PLAN, **change))

    def test_retries_cannot_be_allocated_to_new_work(self):
        with self.assertRaisesRegex(ValueError, "section"):
            self.run.register("extra", "retry", PLAN)

    def test_cumulative_section_limit_uses_all_banks(self):
        self.complete()
        self.run.seal("purchase", {})
        with self.assertRaisesRegex(ledger.Stop, "allocation"):
            self.open().register("another", "discovery", dict(size=1, cost=1))

    def test_completed_bank_needs_a_decision_before_another_opens(self):
        self.complete()
        with self.assertRaisesRegex(ValueError, "Seal"):
            self.run.register("challenge", "final", PLAN)

    def test_ordinal_offsets_survive_retries_and_repeated_registration(self):
        self.run.register("purchase", "discovery", PLAN)
        self.run.reserve("purchase", 1, "remote")
        self.complete()
        self.run.seal("purchase", dict(winner="deep"))
        self.run.register("challenge", "final", PLAN)
        resumed = self.open()
        resumed.register("purchase", "discovery", dict(reversed(list(PLAN.items()))))
        resumed.register("challenge", "final", PLAN)
        self.assertEqual((0, 2), (resumed.offset("purchase"), resumed.offset("challenge")))

    def test_incomplete_bank_cannot_inform_next_decision(self):
        self.run.register("purchase", "discovery", PLAN)
        self.run.finish(self.run.reserve("purchase", 1, "local"), RESULT)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.run.seal("purchase", dict(winner="deep"))

    def test_decision_is_immutable(self):
        self.complete()
        self.run.seal("purchase", dict(winner="deep"))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.open().seal("purchase", dict(winner="fast"))

    def test_matching_decision_replayed_without_refit(self):
        self.complete()
        decision = dict(winner="fast", weights={"opportunity": 1.2})
        self.run.seal("purchase", decision)
        resumed = self.open()
        resumed.seal("purchase", decision)
        self.assertEqual(decision, resumed.summary("purchase"))

    def test_unfinished_attempts_are_charged_and_resume_in_index_order(self):
        self.run.register("purchase", "discovery", PLAN)
        self.run.reserve("purchase", 0, "remote")
        self.run.finish(self.run.reserve("purchase", 1, "local"), RESULT)
        self.run.db.close()
        resumed = self.open()
        for idx in resumed.pending("purchase"):
            resumed.finish(resumed.reserve("purchase", idx, "remote"), dict(RESULT, retry=True))
        status = json.loads(json.dumps(resumed.status()))
        self.assertEqual([(0, dict(RESULT, retry=True)), (1, RESULT)],
                         list(resumed.records("purchase")))
        self.assertEqual(dict(discovery=6, retry=3, final=0), status["spentBySection"])
        self.assertEqual(dict(local=3, remote=3), status["completedExecutions"])
        self.assertEqual((9, 20, 3), (status["charged"], status["limit"], status["retryCharged"]))
        self.assertEqual({"purchase": 2}, status["completedDeals"])
        self.assertGreaterEqual(status["lastReceipt"], status["started"])

    def test_superseded_worker_cannot_report_a_result(self):
        self.run.register("purchase", "discovery", PLAN)
        lost = self.run.reserve("purchase", 0, "remote")
        resumed = self.open()
        resumed.reserve("purchase", 0, "local")
        with self.assertRaisesRegex(ValueError, "superseded"):
            resumed.finish(lost, RESULT)

    def test_reserve_cannot_charge_finished_deal(self):
        self.complete()
        with self.assertRaisesRegex(ValueError, "completed"):
            self.run.reserve("purchase", 1, "remote")

    def test_repeated_receipt_cannot_change_counts(self):
        self.run.register("purchase", "discovery", PLAN)
        handle = self.run.reserve("purchase", 0, "remote")
        self.run.finish(handle, RESULT)
        with self.assertRaisesRegex(ValueError, "completed"):
            self.run.finish(handle, RESULT)

    def test_out_of_range_requests_do_not_consume_capacity(self):
        self.run.register("purchase", "discovery", PLAN)
        for idx in (-1, 2, 0.5, True):
            with self.subTest(idx=idx), self.assertRaisesRegex(ValueError, "outside"):
                self.run.reserve("purchase", idx, "remote")
        self.assertEqual(0, self.run.status()["charged"])

    def test_partial_or_malformed_receipt_cannot_shrink_charge(self):
        self.run.register("purchase", "discovery", PLAN)
        handle = self.run.reserve("purchase", 0, "remote")
        for executions in (0, 2, 4, 3.0, True):
            with self.subTest(executions=executions), self.assertRaisesRegex(ValueError, "exact"):
                self.run.finish(handle, dict(executions=executions))
        self.assertEqual([], list(self.run.records("purchase")))
        self.assertEqual(3, self.run.status()["charged"])

    def test_four_attempt_limit_applies_even_with_spare_retry_budget(self):
        self.run.register("small", "discovery", dict(size=1, cost=1))
        for _ in range(4):
            self.run.reserve("small", 0, "remote")
        with self.assertRaisesRegex(ledger.Stop, "Four unsuccessful"):
            self.open().reserve("small", 0, "local")

    def test_retries_cannot_borrow_from_final(self):
        self.run.register("purchase", "discovery", PLAN)
        for _ in range(3):
            self.run.reserve("purchase", 0, "remote")
        with self.assertRaisesRegex(ledger.Stop, "retry allocation"):
            self.open().reserve("purchase", 0, "local")

    def test_pending_pages_do_not_hold_a_read_transaction(self):
        run = ledger.Ledger(sqlite3.connect(":memory:"), "large", dict(stage=4099, retry=0), 60)
        self.addCleanup(run.db.close)
        run.register("test", "stage", dict(size=4099, cost=1))
        for idx in (4098, 2048, 2047):
            run.finish(run.reserve("test", idx, "worker"), dict(executions=1))
        pending = run.pending("test")
        first = next(pending)
        run.finish(run.reserve("test", first, "worker"), dict(executions=1))
        self.assertEqual([i for i in range(1, 4099) if i not in (2047, 2048, 4098)], list(pending))

    def test_status_reads_counters_without_scanning_attempts(self):
        self.complete()
        queries = []
        self.run.db.set_trace_callback(queries.append)
        self.run.status()
        self.assertFalse(any("from attempts" in query.lower() for query in queries))

    def test_mixed_cpu_instrumentation_tracks_measurement_coverage(self):
        self.run.register("purchase", "discovery", PLAN)
        self.run.finish(self.run.reserve("purchase", 0, "local"), dict(RESULT, cpuNanos=27))
        self.run.finish(self.run.reserve("purchase", 1, "remote"), RESULT)
        status = self.open().status()
        self.assertEqual((27, 1), (status["cpuNanos"], status["cpuReceipts"]))
        self.assertEqual(1, status["banks"]["purchase"]["cpuReceipts"])

    def test_interrupted_receipt_rolls_back_worker_and_bank_counts(self):
        self.run.register("purchase", "discovery", PLAN)
        handle = self.run.reserve("purchase", 0, "local")
        self.run.db.execute("""CREATE TRIGGER outage BEFORE INSERT ON workers
            BEGIN SELECT RAISE(ABORT, 'simulated outage'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "outage"):
            self.run.finish(handle, RESULT)
        resumed = self.open()
        self.assertEqual(0, resumed.status()["completedDeals"]["purchase"])
        self.assertEqual([], list(resumed.records("purchase")))


if __name__ == "__main__":
    unittest.main()
