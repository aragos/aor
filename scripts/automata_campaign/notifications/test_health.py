"""Exercise campaign monitoring against temporary markers and consecutive status samples."""
from pathlib import Path
import tempfile
import unittest

if __package__:
    from .health import health
else:
    from health import health


class CampaignHealthTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.tracking = {}

    def check(self, now=10_000, *, running=True, free_gib=20, **fields):
        status = dict(state="running", started=9_000, updated=now, deadline=20_000,
                      lastReceipt=now, retryCharged=0, completedExecutions={"local": 8, "remote": 10})
        status.update(fields)
        return health(self.root, status, self.tracking, now, running=running,
                      free_bytes=free_gib * 1024**3)

    def test_stop_marker_wins_over_stale_live_status_and_inactive_job(self):
        (self.root / "stopped").touch()
        issues = self.check(running=False, updated=9_500, reason="Receipt mismatch")
        self.assertEqual(set(issues), {"stopped"})
        self.assertIn("Receipt mismatch", issues["stopped"][1])

    def test_terminal_error_needs_no_marker(self):
        for state in ("incomplete", "failed", "stopped"):
            with self.subTest(state=state):
                self.assertEqual(set(self.check(state=state)), {"stopped"})

    def test_pause_does_not_look_like_machine_failure(self):
        (self.root / "pause").touch()
        self.assertEqual(set(self.check(running=False, lastReceipt=9_000)), {"pause"})

    def test_missing_status_is_reported(self):
        issues = health(self.root, {}, self.tracking, 10_000, running=True, free_bytes=20 * 1024**3)
        self.assertEqual(set(issues), {"unreadable"})

    def test_review_request_preserves_the_decision(self):
        issues = self.check(state="waiting_for_review", reason="Approve a new search limit?",
                            running=False)
        self.assertEqual(set(issues), {"input"})
        self.assertIn("Approve a new search limit?", issues["input"][1])

    def test_explicit_input_request_while_running(self):
        for flag in ("needsInput", "requiresInput"):
            with self.subTest(flag=flag):
                self.assertEqual(set(self.check(**{flag: True})), {"input"})

    def test_completion_waits_for_publication_before_warning(self):
        self.assertEqual(self.check(state="complete", updated=9_900, running=False), {})

    def test_finished_requires_final_report(self):
        (self.root / "finished").touch()
        self.assertEqual(set(self.check(state="complete", running=False)), {"missing-report"})

    def test_finished_requires_complete_status(self):
        (self.root / "finished").touch()
        (self.root / "report.md").touch()
        self.assertEqual(set(self.check(running=False)), {"missing-report"})

    def test_completed_run_after_deadline_has_no_worker_alerts(self):
        (self.root / "finished").touch()
        (self.root / "report.md").touch()
        self.assertEqual(self.check(state="complete", running=False, deadline=9_999), {})

    def test_unfinished_at_the_deadline_needs_attention(self):
        self.assertEqual(set(self.check(deadline=10_000)), {"deadline"})

    def test_missing_coordinator_is_immediately_actionable(self):
        self.assertEqual(set(self.check(running=False)), {"coordinator"})

    def test_stale_heartbeat_takes_priority_over_stale_receipts(self):
        self.assertEqual(set(self.check(updated=9_699, lastReceipt=9_200)), {"heartbeat"})

    def test_active_coordinator_without_progress(self):
        self.assertEqual(set(self.check(lastReceipt=9_399)), {"stalled"})

    def test_stall_before_first_receipt_uses_campaign_start(self):
        self.assertEqual(set(self.check(lastReceipt=None, started=9_399)), {"stalled"})

    def test_analysis_can_outlast_the_dispatch_heartbeat(self):
        self.assertEqual(self.check(state="analyzing", updated=9_200, lastReceipt=9_100), {})

    def test_stuck_analysis_reports_its_own_timeout(self):
        self.assertEqual(set(self.check(state="analyzing", updated=6_399)), {"analysis"})

    def test_analysis_resets_the_worker_inactivity_clock(self):
        self.check()
        self.check(10_100, state="analyzing")
        self.assertEqual(self.check(10_500), {})

    def test_callisto_slowdown_does_not_imply_a_local_stall(self):
        self.check()
        issues = self.check(10_300, completedExecutions={"local": 91, "remote": 10})
        self.assertEqual(set(issues), {"remote"})
        self.assertIn("Callisto", issues["remote"][0])

    def test_reconnect_before_five_minutes_does_not_generate_an_alert(self):
        self.check()
        issues = self.check(10_299, completedExecutions={"local": 91, "remote": 10},
                            workersCoolingDown=10)
        self.assertEqual(issues, {})

    def test_remote_receipts_clear_the_worker_problem(self):
        self.check()
        self.check(10_300, completedExecutions={"local": 91, "remote": 10})
        self.assertEqual(self.check(10_301, completedExecutions={"local": 92, "remote": 11}), {})

    def test_historical_retries_do_not_trigger_a_new_incident(self):
        self.assertEqual(self.check(retryCharged=2_000), {})

    def test_retry_burst_and_disk_shortage_both_reach_the_user(self):
        self.check(retryCharged=17)
        issues = self.check(10_060, retryCharged=77, free_gib=11)
        self.assertEqual(set(issues), {"disk", "retries"})

    def test_repeated_poll_of_same_failure_does_not_extend_it(self):
        self.check()
        self.check(10_060, retryCharged=60)
        self.check(10_180, updated=10_060, retryCharged=60)
        issues = self.check(10_360, retryCharged=60, completedExecutions={"local": 12, "remote": 15})
        self.assertEqual(issues, {})

    def test_isolated_failures_do_not_accumulate_across_snapshots(self):
        self.check()
        self.check(10_060, retryCharged=30)
        self.assertEqual(self.check(10_120, retryCharged=60), {})
