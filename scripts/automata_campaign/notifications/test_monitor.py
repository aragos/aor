"""Exercise mail decisions and retries with local fakes only."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import Mock

import gmail
import install
import monitor


class MonitorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = datetime(2026, 12, 19, 9, 0, tzinfo=monitor.EASTERN).timestamp()
        self.state = dict(manifest="0" * 64, enrolled=self.now - 3600)
        self.status = dict(state="running", started=self.now-120, deadline=self.now+172800,
                           banks={}, limit=12000000, charged=20, completedExecutions=dict(local=4, remote=16))

    def tick(self, running=True):
        self.status.update(updated=self.now, lastReceipt=self.now)
        monitor.prepare(self.root, self.status, self.state, self.now, running, 20*1024**3)
        return [m["kind"] for m in self.state.get("pending", [])]

    def test_one_send_per_day_even_after_restart(self):
        self.tick()
        sender = Mock()
        sender.send.return_value = "msg"
        monitor.deliver(self.state, self.now, sender, lambda: None)
        self.state = json.loads(json.dumps(self.state))
        self.assertEqual([], self.tick())
        self.assertEqual(self.state["previous"]["charged"], 20)

    def test_first_briefing_due_same_evening(self):
        self.now += 10*3600
        self.assertEqual(["daily"], self.tick())

    def test_daily_subject_and_opening_give_the_outcome(self):
        self.status["banks"]["confirm"] = dict(sealed=True, section="integration")
        (self.root / "results").mkdir()
        evidence = dict(decision=dict(counts={"4": dict(candidate=dict(gain=.035, lower=.01))}))
        (self.root / "results/confirm.json").write_text(json.dumps(evidence))
        self.tick()
        item = self.state["pending"][0]
        self.assertIn("repeat test against Hard at 4 players", item["subject"])
        self.assertTrue(item["subject"].endswith(item["body"].splitlines()[0].rstrip(".")))

    def test_no_briefing_before_first_nine_am(self):
        self.now -= 1
        self.assertEqual([], self.tick())

    def test_repeated_checks_do_not_repeat_active_alert(self):
        (self.root / "stopped").touch()
        self.tick()
        self.assertEqual(["alert"], self.tick())

    def test_brief_coordinator_restart_does_not_alert(self):
        self.tick(running=False)
        self.now += 90
        self.assertEqual(["daily"], self.tick())

    def test_missing_coordinator_alerts_when_confirmed(self):
        self.tick(running=False)
        self.now += 60
        self.assertIn("alert", self.tick(running=False))

    def test_resume_then_new_pause_creates_another_incident(self):
        self.status.update(state="paused")
        self.tick()
        self.status.update(state="running")
        self.tick()
        self.status.update(state="paused")
        self.assertEqual(2, self.tick().count("alert"))

    def test_input_does_not_wait_for_daily(self):
        self.now -= 60
        self.status.update(state="needs_input", reason="Decide next experiment")
        self.assertEqual(["alert"], self.tick())
        self.assertTrue(self.state["pending"][0]["body"].startswith(
            "Your input is needed. Decide next experiment"))

    def test_review_immediate_and_once_only(self):
        self.now -= 60
        for marker in ("report.md", "review.json", "finished"):
            (self.root / marker).touch()
        self.status.update(state="complete")
        self.tick(running=False)
        self.assertEqual(["final"], self.tick(running=False))
        self.assertIn("Review requested", self.state["pending"][0]["subject"])

    def test_ambiguous_send_reconciles_sent_before_retry(self):
        self.tick()
        sender = Mock()
        sender.send.side_effect = TimeoutError
        saved = []
        def snapshot():
            saved.append(json.loads(json.dumps(self.state)))
        with self.assertRaises(TimeoutError):
            monitor.deliver(self.state, self.now, sender, snapshot)
        sender.find.return_value = "sent-id"
        recovered = saved[-1]
        monitor.deliver(recovered, self.now + 60, sender, lambda: None)
        self.assertEqual(1, sender.send.call_count)
        self.assertEqual("sent-id", recovered["sent"][0]["message"])

    def test_ambiguous_send_allows_gmail_to_index_receipt(self):
        self.tick()
        sender = Mock()
        sender.find.return_value = None
        self.state["pending"][0]["attempted"] = self.now
        monitor.deliver(self.state, self.now + 60, sender, lambda: None)
        sender.send.assert_not_called()

    def test_install_has_poll_and_immediate_triggers_and_preserves_history(self):
        data = b'{"smoke":false}'
        (self.root / "manifest.json").write_bytes(data)
        (self.root / "verified.json").write_text(json.dumps(dict(manifest=sha256(data).hexdigest())))
        account = "research@example.com"
        spec = plistlib.loads(install.prepare(self.root, account).read_bytes())
        self.assertTrue(spec["RunAtLoad"])
        self.assertEqual(60, spec["StartInterval"])
        self.assertIn(str(self.root / "finished"), spec["WatchPaths"])
        self.assertIn(str(self.root / "stopped"), spec["WatchPaths"])
        with self.assertRaises(FileExistsError):
            install.prepare(self.root, account)

    def test_reading_current_gmail_response(self):
        result = {"content": [{"type":"text", "text":'{"id":"sent-id"}'}]}
        self.assertEqual("sent-id", gmail.payload(result, "id"))

    def test_email_emphasizes_the_result_and_escapes_all_dynamic_text(self):
        html = gmail.format_body("A & B\n\nFindings\n<unsafe>\n\nNotes", "ref<1>")
        self.assertIn("<strong>A &amp; B</strong>", html)
        self.assertIn("<strong>Findings</strong><br>&lt;unsafe&gt;", html)
        self.assertIn("<p>Notes</p>", html)
        self.assertIn("<small>ref&lt;1&gt;</small>", html)

    def test_connector_errors_are_not_receipts(self):
        with self.assertRaises(gmail.Unavailable):
            gmail.payload(dict(isError=True, id="request"), "id")
