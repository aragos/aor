"""Contracts for the offline research ledger and private report delivery."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import plistlib
import sqlite3
import tempfile
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

from scripts.strategy_lab import (
    campaign, checkpoints, delivery, email_digest, email_reports, investigators, reports, schedule, store,
)


class StudyLedgerTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = store.connect(Path(directory.name) / "lab.db")
        self.addCleanup(self.db.close)
        self.when = "2026-12-02T16:00:00.000000+00:00"
        self.db.execute("INSERT INTO games VALUES(?,?,?,NULL,?,?)",
                        ("opening", "{}", 1, 3, self.when))
        self.frame = {"cursor": 3, "stage": "BIDDING", "turn": None, "actors": ["p1", "p2"], "scores": []}
        self.db.execute("INSERT INTO positions VALUES(?,?,?,?,?)",
                        ("opening", 3, '["a","b","c"]', json.dumps(self.frame), self.when))

    def move_row(self, cursor, seat, command):
        self.db.execute("INSERT INTO moves VALUES(?,?,?,?,?,?,?)",
                        ("opening", cursor, seat, command, "own plan", "agent", self.when))

    def test_rematch_inherits_only_earlier_seat_memory(self):
        self.move_row(3, "p1", "bid-capital 2")
        store.put_position(self.db, "opening", ["d"], {**self.frame, "cursor": 4})
        self.move_row(4, "p2", "buy-tokens 15")
        store.fork(self.db, "opening", 4, "rematch")
        rows = self.db.execute("SELECT seat,plan FROM moves WHERE game='rematch'").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("p1", "own plan")])

    def test_rematch_retains_the_original_hard_checkpoint(self):
        self.db.execute("INSERT INTO baselines VALUES('opening','version-1','first-checkpoint')")
        store.fork(self.db, "opening", 3, "rematch")
        pin = self.db.execute("SELECT version,sha256 FROM baselines WHERE game='rematch'").fetchone()
        self.assertEqual(tuple(pin), ("version-1", "first-checkpoint"))

    def test_each_table_size_receives_each_map_and_draw_combination(self):
        variants = {}
        for number in range(1, 17):
            count, options = campaign.table_configuration(number)
            variants.setdefault(count, set()).add((options["map"], options["draw-three-keep-two"]))
        expected = {(board, deal) for board in ("standard", "european") for deal in ("enabled", "disabled")}
        self.assertEqual(variants, {count: expected for count in (3, 4, 5, 6)})

    def test_four_player_tables_rotate_the_first_reasoning_seat(self):
        header = json.dumps({"players": [{"id": seat} for seat in ("p1", "p2", "p3", "p4")]})
        assignments = []
        for number in (1, 5, 9, 13):
            game = f"table-{number:03}"
            self.db.execute("INSERT INTO games VALUES(?,?,1,NULL,3,?)", (game, header, self.when))
            seats = campaign.roster(self.db, game)
            assignments.append(next(seat for seat, (model, _) in seats.items() if model == campaign.SOL))
        self.assertEqual(assignments, ["p1", "p2", "p3", "p4"])

    def test_stale_move_cannot_overwrite_a_sealed_submission(self):
        self.move_row(3, "p1", "bid-capital 2")
        with self.assertRaisesRegex(ValueError, "conflicting"):
            store.move(self.db, None, "opening", 3, "p1", "bid-capital 7", "own plan", "agent")

    def test_identical_retry_returns_durable_receipt(self):
        self.move_row(3, "p1", "bid-capital 2")
        result = store.move(self.db, None, "opening", 3, "p1", "bid-capital 2", "own plan", "agent")
        self.assertEqual(self.frame, result)

    def test_report_excludes_inherited_decisions(self):
        self.move_row(3, "p1", "bid-capital 2")
        store.put_position(self.db, "opening", ["d"], {**self.frame, "cursor": 4})
        store.fork(self.db, "opening", 4, "rematch")
        result = reports.report(self.db, datetime.fromisoformat("2026-12-03T02:01:00+00:00"))
        self.assertIn("agent 1.", result)

    def test_report_keeps_the_agent_table_visible_during_verification(self):
        for index, game in enumerate(("table-001", "case-a", "case-b", "case-c", "case-d")):
            stamp = f"2026-12-02T16:0{index}:00.000000+00:00"
            self.db.execute("INSERT INTO games VALUES(?,?,1,NULL,3,?)", (game, "{}", stamp))
            self.db.execute("INSERT INTO positions VALUES(?,3,'[]',?,?)", (game, json.dumps(self.frame), stamp))
        result = reports.report(self.db, datetime.fromisoformat("2026-12-03T02:01:00+00:00"))
        self.assertIn("table-001 at entry 3", result)
        self.assertIn("case-d at entry 3", result)

    def test_postgame_forks_without_giving_the_reviewer_notes_to_the_seat(self):
        self.move_row(3, "p1", "bid-capital 2")
        store.put_position(self.db, "opening", ["d"], {**self.frame, "cursor": 4, "stage": "FINISHED"})
        self.db.execute("INSERT INTO seats VALUES('opening','p1','agent','original brief')")
        result = dict(topic="Capital auction", cursor="3", seat="p1", cue="public bid opportunity",
                      plan="retain cash", counter="bid for earlier choice", evidence="postgame detail",
                      next_test="fresh deals", question="")
        with patch.object(campaign.players, "infer", return_value=result):
            campaign.review(self.db, "opening")
        brief = self.db.execute("SELECT brief FROM seats WHERE game='opening-counter'").fetchone()[0]
        self.assertIn("bid-capital 2", brief)
        self.assertNotIn("postgame detail", brief)
        self.assertEqual(campaign.independent_lessons(self.db, "opening-counter"), [])

    def test_completed_independent_deal_can_supply_general_lessons(self):
        store.put_position(self.db, "opening", ["d"], {**self.frame, "cursor": 4, "stage": "FINISHED"})
        store.note(self.db, "opening", 3, "Cash", "mixed", "a cue", "the plan", "a counter",
                   "private postgame detail", "fresh deal")
        self.db.execute("INSERT INTO games VALUES('fresh','{}',2,NULL,3,?)", (self.when,))
        results = campaign.independent_lessons(self.db, "fresh")
        self.assertEqual([r["plan"] for r in results], ["the plan"])
        self.assertNotIn("private postgame detail", str(results))

    def test_rematch_revises_the_same_topic_for_future_games(self):
        self.move_row(3, "p1", "bid-capital 2")
        end = {**self.frame, "cursor": 4, "stage": "FINISHED"}
        store.put_position(self.db, "opening", ["d"], end)
        store.note(self.db, "opening", 3, "Capital", "hypothesis", "auction", "bid 2",
                   "outbid", "original game", "try a higher bid")
        store.fork(self.db, "opening", 3, "rematch")
        self.db.execute("INSERT INTO moves VALUES('rematch',3,'p1','bid-capital 5','','agent',?)",
                        (self.when,))
        store.put_position(self.db, "rematch", ["e"], end)
        self.db.execute("INSERT INTO games VALUES('fresh','{}',2,NULL,3,?)", (self.when,))
        assessment = dict(status="mixed", cue="auction", plan="weigh the cash cost",
                          counter="choose second", evidence="same winner", next_test="fresh deals", question="")
        with patch.object(campaign.players, "infer", return_value=assessment) as reviewer:
            campaign.review(self.db, "rematch")
        choices = reviewer.call_args.args[2]["choicesAtFork"]
        self.assertEqual([choice["command"] for choice in choices], ["bid-capital 2", "bid-capital 5"])
        self.assertEqual(campaign.independent_lessons(self.db, "fresh"), [
            dict(topic="Capital", cue="auction", plan="weigh the cash cost", counter="choose second", status="mixed")
        ])

    def test_missed_reports_are_prepared_once_in_window_order(self):
        at = datetime.fromisoformat("2026-12-03T14:01:00+00:00")
        delivery.prepare(self.db, "thread", at)
        delivery.prepare(self.db, "thread", at)
        slots = [r["slot"] for r in self.db.execute("SELECT slot FROM deliveries ORDER BY slot")]
        self.assertEqual(slots, ["2026-12-03T02:00:00+00:00", "2026-12-03T14:00:00+00:00"])

    def test_busy_chat_keeps_one_receipt_across_retries(self):
        class BusyChat:
            def __init__(self):
                self.items = []

            def queue(self, thread):
                return self.items

            def call(self, method, params):
                if method == "thread/read":
                    return {"thread": {"id": params["threadId"]}}
                if method == "thread/queue/add":
                    queued = {"id": "receipt", "clientUserMessageId": params["clientUserMessageId"]}
                    self.items.append(queued)
                    return {"queuedSubmission": queued}
                raise RuntimeError("thread already has an active writer")
        chat = BusyChat()
        delivery.prepare(self.db, "thread", datetime.fromisoformat("2026-12-03T02:01:00+00:00"))
        delivery.deliver(self.db, "thread", chat)
        delivery.deliver(self.db, "thread", chat)
        self.assertEqual(len(chat.items), 1)
        self.assertEqual(self.db.execute("SELECT state FROM deliveries").fetchone()[0], "queued")

    def test_spring_report_spans_local_clock_change(self):
        start, end = reports.window(datetime.fromisoformat("2027-03-14T13:02:00+00:00"))
        self.assertEqual((start.hour, end.hour), (21, 9))
        elapsed = end.astimezone(timezone.utc) - start.astimezone(timezone.utc)
        self.assertEqual(elapsed.total_seconds(), 11 * 3600)

    def test_completed_report_requires_the_accepted_turn_receipt(self):
        class IdleChat:
            def queue(self, thread):
                return []

            def call(self, method, params):
                return {"thread/read": {"thread": {"id": "thread"}},
                        "thread/queue/add": {"queuedSubmission": {"id": "receipt"}},
                        "thread/resume": {}, "thread/queue/start": {"turn": {"id": "turn"}}}[method]

            def read(self):
                return {"method": "turn/completed", "params": {"turn": {"id": "turn", "status": "completed"}}}
        delivery.prepare(self.db, "thread", datetime.fromisoformat("2026-12-03T02:01:00+00:00"))
        delivery.deliver(self.db, "thread", IdleChat())
        state = self.db.execute("SELECT state FROM deliveries").fetchone()[0]
        self.assertEqual(state, "completed")

    def prepare_email(self):
        at = datetime.fromisoformat("2026-12-04T02:10:00+00:00")
        email_reports.configure(self.db, "player@example.com", at)
        settings = email_reports.route(self.db)
        first_slot = datetime.fromisoformat(settings["first_slot"])
        delivery.prepare(self.db, "mailto:" + settings["recipient"], at, first_slot, render=email_digest.render)
        return settings

    def test_email_starts_with_the_last_closed_window(self):
        settings = self.prepare_email()
        self.assertEqual([r["slot"] for r in self.db.execute("SELECT slot FROM deliveries")],
                         ["2026-12-04T02:00:00+00:00"])
        self.assertIsNone(settings["activated"])

    def report_table(self, game, controllers, winners, *, stage="FINISHED", ended=None):
        self.db.execute("INSERT INTO games VALUES(?,?,1,NULL,3,?)", (game, "{}", self.when))
        seats = [(f"p{index}", controller) for index, controller in enumerate(controllers, 1)]
        self.db.executemany("INSERT INTO seats VALUES(?,?,?,'')",
                            [(game, seat, controller) for seat, controller in seats])
        scores = [{"player": seat, "winner": seat in winners} for seat, _ in seats]
        frame = {**self.frame, "stage": stage, "scores": scores}
        self.db.execute("INSERT INTO positions VALUES(?,3,'[]',?,?)",
                        (game, json.dumps(frame), ended or self.when))

    def test_hard_record_counts_only_finished_independent_mixed_campaign_deals_as_of_the_slot(self):
        mixed = (campaign.HARD, campaign.SOL, campaign.ASTRA)
        self.report_table("table-001", mixed, {"p1"})
        store.fork(self.db, "table-001", 3, "table-999")
        self.report_table("table-002", (campaign.SOL,) * 3, {"p1"})
        self.report_table("table-003", (campaign.HARD,) * 3, {"p1"})
        self.report_table("table-004", mixed, set(), stage="EXPANSION")
        self.report_table("table-005", mixed, {"p2"}, ended="2026-12-04T01:00:00.000000+00:00")
        self.report_table("table-006-control", mixed, {"p2"})
        record = email_digest.hard_record(self.db, "2026-12-03T02:00:00.000000+00:00")
        self.assertEqual(record, "Released Hard won the only independent deal against research agents.")

    def test_sharing_first_with_hard_is_distinct_from_beating_every_hard_seat(self):
        mixed = (campaign.SOL, campaign.HARD, campaign.HARD)
        self.report_table("table-001", mixed, {"p1", "p2"})
        self.report_table("table-002", mixed, {"p1"})
        record = email_digest.hard_record(self.db, "2026-12-03T02:00:00.000000+00:00")
        self.assertEqual(record, "Research agents finished ahead of released Hard on 1 of 2 "
                                 "independent deals. They shared first place with Hard on 1.")

    def test_digest_reads_the_latest_assessment_before_the_window_cutoff(self):
        dates = ["2026-12-02T16:15:00.000000+00:00", "2026-12-02T20:15:00.000000+00:00",
                 "2026-12-03T02:00:00.000000+00:00"]
        with patch.object(store, "now", side_effect=dates):
            for evidence in ("first hypothesis", "revised result", "next window's result"):
                store.note(self.db, "opening", 3, "Commodity timing", "mixed", "cue", "plan",
                           "counter", evidence, "Test early payment against holding.")
        answer = {"learned": "Timing changed a purchase.", "hard_test": "", "next_test": "Test payment timing."}
        with patch.object(email_digest.players, "infer", return_value=answer) as writer:
            email_digest.render(self.db, datetime.fromisoformat("2026-12-03T02:10:00+00:00"))
        notes = writer.call_args.args[2]["notebook"]
        self.assertEqual([(n["evidence"], n["new_this_window"]) for n in notes], [("revised result", 1)])

    def test_quiet_window_retains_a_held_out_result_after_newer_exploratory_topics(self):
        finding = "Waiting won more four-player games than released Hard on 200 held-out deals."
        with patch.object(store, "now", return_value=self.when):
            store.note(self.db, "opening", 3, "Waiting compared with released Hard", "supported",
                       "cue", "plan", "counter", finding, "Repeat at five players.")
            for number in range(16):
                store.note(self.db, "opening", 3, f"Open question {number}", "mixed", "cue", "plan",
                           "counter", "One outcome", "Try an alternative.")

        def summarize(_model, _instructions, data, _fields):
            recorded = next(n for n in data["notebook"] if n["topic"] == "Waiting compared with released Hard")
            return {"learned": "Waiting helped in four-player games.", "hard_test": recorded["evidence"],
                    "next_test": "Compare both options on fresh five-player deals."}

        with patch.object(email_digest.players, "infer", side_effect=summarize):
            digest = email_digest.render(self.db, datetime.fromisoformat("2026-12-03T14:00:00+00:00"))
        self.assertIn("What we learned\nNo new strategy finding this window.", digest)
        self.assertIn("Does anything beat Hard?\n" + finding, digest)

    def test_scheduled_email_sends_conclusions_from_the_notebook(self):
        at = datetime.fromisoformat("2026-12-03T02:01:00+00:00")
        path = Path(self.db.execute("PRAGMA database_list").fetchone()["file"])
        email_reports.configure(self.db, "player@example.com", at)
        self.move_row(3, "p1", "attack lyons")
        with patch.object(store, "now", return_value=self.when):
            store.note(self.db, "opening", 3, "Timing a payout", "mixed", "cue", "plan", "counter",
                       "A rival could afford another purchase, yet the winner stayed the same.",
                       "Compare paying now with holding on fresh deals.")
        summary = {"learned": "Funding an extra purchase left the winner unchanged on one deal.",
                   "hard_test": "", "next_test": "Compare paying now with holding on fresh deals."}
        with patch.object(email_reports, "datetime", wraps=datetime) as clock, \
                patch.object(email_digest.players, "infer", return_value=summary) as writer, \
                patch.object(email_reports, "GmailSession"), patch.object(email_reports, "Gmail") as gmail:
            clock.now.return_value = at
            gmail.return_value.send.return_value = "mail-receipt"
            email_reports.check(path)
            email_reports.check(path)
        writer.assert_called_once()
        gmail.return_value.send.assert_called_once()
        _, _, body = gmail.return_value.send.call_args.args
        self.assertEqual(body.partition("\n\nResearch report ")[0],
                         "What we learned\nFunding an extra purchase left the winner unchanged on one deal.\n\n"
                         "Does anything beat Hard?\nNo strategy has shown it can consistently beat Hard. "
                         "No independent deal between research agents and released Hard has finished yet.\n\n"
                         "What's worth testing next\nCompare paying now with holding on fresh deals.")

    def test_gmail_receipt_switches_reporting_once(self):
        settings = self.prepare_email()
        gmail = Mock()
        gmail.send.return_value = "provider-message-id"
        email_reports.send_pending(self.db, settings, gmail)
        email_reports.send_pending(self.db, settings, gmail)
        recipient, subject, body = gmail.send.call_args.args
        self.assertEqual((recipient, subject), ("player@example.com", "AoR research · Dec 03, 2026 · 09 PM EST"))
        self.assertIn("Research report AOR", body)
        self.assertNotIn("research checkout", body)
        gmail.send.assert_called_once()
        self.assertEqual(tuple(self.db.execute("SELECT state,queued_id FROM deliveries").fetchone()),
                         ("sent", "provider-message-id"))
        self.assertIsNotNone(email_reports.route(self.db)["activated"])

    def test_missing_authorization_keeps_the_report_ready(self):
        settings = self.prepare_email()
        gmail = Mock()
        gmail.send.side_effect = email_reports.MailUnavailable("Authorization required")
        with self.assertRaises(email_reports.MailUnavailable):
            email_reports.send_pending(self.db, settings, gmail)
        self.assertEqual(self.db.execute("SELECT state FROM deliveries").fetchone()[0], "ready")
        self.assertIsNone(email_reports.route(self.db)["activated"])

    def test_ambiguous_send_reconciles_with_sent_mail_without_resending(self):
        settings = self.prepare_email()
        gmail = Mock()
        gmail.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            email_reports.send_pending(self.db, settings, gmail)
        gmail.find_sent.return_value = "found-in-sent"
        email_reports.send_pending(self.db, settings, gmail)
        gmail.send.assert_called_once()
        self.assertEqual(self.db.execute("SELECT queued_id FROM deliveries").fetchone()[0], "found-in-sent")

    def test_recipient_must_be_a_single_address(self):
        with self.assertRaises(ValueError):
            email_reports.configure(self.db, "first@example.com,second@example.com", datetime.now(timezone.utc))

    def test_gmail_adapter_uses_the_connected_recipient_schema(self):
        chat = Mock()
        tool = {"inputSchema": {"properties": {"to": {"type": "array"}, "subject": {}, "body": {}},
                                "required": ["to", "subject", "body"]}}
        chat.call.side_effect = [{"thread": {"id": "temporary"}},
                                 {"data": [{"tools": {"gmail.send_email": tool}}]},
                                 {"content": [{"type": "text", "text": '{"message":{"id":"provider-id"}}'}]}]
        receipt = email_reports.Gmail(chat).send("player@example.com", "Subject", "Digest")
        self.assertEqual(chat.call.call_args.args[1]["arguments"],
                         {"to": ["player@example.com"], "subject": "Subject", "body": "Digest"})
        self.assertEqual(receipt, "provider-id")

    def test_provider_rejection_of_account_consent_is_retryable(self):
        response = {"isError": True, "content": [{"type": "text", "text": "UNAUTHENTICATED"}]}
        with self.assertRaises(email_reports.MailUnavailable):
            email_reports.message_id(response)

    def test_gmail_sends_the_digest_as_a_mime_part(self):
        chat = Mock()
        schema = {"properties": {"to": {"type": "string"}, "subject": {}, "payload": {}, "response_fields": {}},
                  "required": ["to", "subject", "payload"]}
        chat.call.side_effect = [{"thread": {"id": "temporary"}},
                                 {"data": [{"tools": {"gmail.send_email": {"inputSchema": schema}}}]},
                                 {"structuredContent": {"message": {"id": "gmail-receipt"}}}]
        receipt = email_reports.Gmail(chat).send("player@example.com", "AoR research", "Spice < Silk & Fur\nNext turn\n\nAORref")
        self.assertEqual(chat.call.call_args.args[1]["arguments"], {
            "to": "player@example.com", "subject": "AoR research", "response_fields": ["id"],
            "payload": {"mime_type": "text/html", "body": {
                "content": "<p>Spice &lt; Silk &amp; Fur<br>Next turn</p>\n<p>AORref</p>"
            }}
        })
        self.assertEqual(receipt, "gmail-receipt")

    def test_email_launch_agent_uses_the_existing_database_without_the_chat(self):
        path = Path(self.db.execute("PRAGMA database_list").fetchone()["file"])
        output = path.parent / "launch"
        schedule.prepare(path, None, output, email_only=True)
        files = list(output.iterdir())
        self.assertEqual([p.name for p in files], ["dev.aragos.aor.agent-strategy-email.plist"])
        args = plistlib.loads(files[0].read_bytes())["ProgramArguments"]
        self.assertEqual(args[2:], ["scripts.strategy_lab.schedule", "deliver-email", "--db", str(path)])

    def prepare_follow_up(self, worker_state):
        self.db.execute(delivery.OUTBOX)
        path = Path(self.db.execute("PRAGMA database_list").fetchone()["file"])
        paired = path.parent / "paired"
        paired.mkdir()
        (paired / "schedule.json").write_text('{"automaticFollowUp": true}')
        (path.parent / "paired-worker.json").write_text(json.dumps({"home": str(paired)}))
        study = sqlite3.connect(paired / "research.sqlite3")
        study.executescript("""
            CREATE TABLE trials(id,verdict,closed,stage,runtime,release,proposal,goal);
            CREATE TABLE proposals(id,setup,rule);
            CREATE TABLE pairs(trial,idx,receipt);
            CREATE TABLE dispositions(trial,status,time);
            CREATE TABLE events(state);
        """)
        study.execute("INSERT INTO events VALUES(?)", (worker_state,))
        study.commit()
        study.close()
        return path, paired / "research.sqlite3"

    def prepared_queue(self, ready=(), last=22):
        return dict(release="release", runtime="pack", ready=list(ready), pending=[], target=6,
                    refillAt=3, lastDiscovery=last)

    def finish_checkpoint(self, db, path, row, **kwargs):
        db.execute("UPDATE deliveries SET state='completed' WHERE thread=? AND slot=?",
                   (row["thread"], row["slot"]))

    def test_idle_refill_without_progress_deduplicates_while_the_queue_remains_low(self):
        path, _ = self.prepare_follow_up("awaiting-new-hypothesis")
        at = datetime.fromisoformat(self.when)
        with patch.object(checkpoints.paired_bridge, "prepare_queue", return_value=self.prepared_queue()), \
                patch.object(checkpoints, "run", side_effect=self.finish_checkpoint) as run:
            for _ in range(2):
                checkpoints.follow_up(self.db, path, "original", at)
            run.assert_called_once()

    def test_running_comparison_triggers_a_batch_before_discovery_goes_idle(self):
        path, _ = self.prepare_follow_up("running")
        with patch.object(checkpoints.paired_bridge, "prepare_queue", return_value=self.prepared_queue([1, 2])), \
                patch.object(checkpoints, "run") as run:
            checkpoints.follow_up(self.db, path, "original", datetime.fromisoformat(self.when))
        row = run.call_args.args[2]
        self.assertIn("4 additional distinct candidates", row["body"])
        self.assertNotEqual(row["thread"], "original")

    def test_consumed_discoveries_allow_another_refill_in_the_same_hour(self):
        path, _ = self.prepare_follow_up("running")
        snapshots = [self.prepared_queue(last=i) for i in (22, 22, 25, 25)]
        with patch.object(checkpoints.paired_bridge, "prepare_queue", side_effect=snapshots), \
                patch.object(checkpoints, "run", side_effect=self.finish_checkpoint) as run:
            for _ in range(2):
                checkpoints.follow_up(self.db, path, "original", datetime.fromisoformat(self.when))
        self.assertEqual(run.call_count, 2)

    def test_well_stocked_queue_runs_without_an_investigator(self):
        path, _ = self.prepare_follow_up("running")
        with patch.object(checkpoints.paired_bridge, "prepare_queue", return_value=self.prepared_queue(range(4))), \
                patch.object(checkpoints, "run") as run:
            checkpoints.follow_up(self.db, path, "original", datetime.fromisoformat(self.when))
        run.assert_not_called()

    def test_qualification_follow_up_selects_the_outstanding_release(self):
        path, ledger = self.prepare_follow_up("running")
        (ledger.parent / "schedule.json").write_text('{"automaticFollowUp":true,"parallelDiscovery":true}')
        with closing(sqlite3.connect(ledger)) as study, study:
            study.executescript("""
                INSERT INTO trials(id,verdict,closed) VALUES(61,'qualification-lead',1),(62,'qualification-lead',2);
                INSERT INTO dispositions VALUES(61,'qualified',3),(61,'released',4),(62,'qualified',5);
            """)
        with patch.object(checkpoints, "run") as run:
            checkpoints.follow_up(self.db, path, "original", datetime.fromisoformat(self.when))
        self.assertIn("Resume trial 62 (qualified)", run.call_args.args[2]["body"])

    def enable_parallel(self):
        path, ledger = self.prepare_follow_up("running")
        (ledger.parent / "schedule.json").write_text('{"automaticFollowUp":true,"parallelDiscovery":true}')
        return path

    def test_distinct_strategies_run_concurrently_and_share_one_queue_snapshot(self):
        path = self.enable_parallel()
        overlap = Barrier(2)

        def checkpoint(db, path, row, *, guidance):
            overlap.wait(timeout=5)
            self.assertIn("up to 4 distinct", row["body"])
            self.assertIn("discovery only", guidance)
            # A concurrent poll for this lane must leave its existing assignment alone.
            investigators.investigate(path, row["thread"].split(":")[-1])
            self.finish_checkpoint(db, path, row)

        queue = dict(self.prepared_queue(), target=24, refillAt=12)
        with patch.object(investigators.paired_bridge, "prepare_queue", return_value=queue) as prepare, \
                patch.object(checkpoints, "run", side_effect=checkpoint) as work, ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda name: investigators.investigate(path, name), ("treasury", "markets")))
            investigators.investigate(path, "treasury")
        prepare.assert_called_once()
        self.assertEqual(prepare.call_args.kwargs, {"inventory_only": True})
        self.assertEqual(work.call_count, 2)
        self.assertEqual(self.db.execute("SELECT COUNT(DISTINCT slot) FROM deliveries WHERE state='completed'")
                         .fetchone()[0], 2)

    def test_interrupted_investigation_resumes_its_receipt_after_worker_progress(self):
        path = self.enable_parallel()
        with patch.object(investigators, "queue_snapshot", side_effect=[
            self.prepared_queue(last=40), self.prepared_queue(last=45)
        ]), patch.object(checkpoints, "run", side_effect=[RuntimeError("interrupted"), None]) as run:
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                investigators.investigate(path, "commodities")
            investigators.investigate(path, "commodities")
        self.assertEqual(run.call_args_list[0].args[2]["slot"], run.call_args_list[1].args[2]["slot"])

    def test_investigator_fixtures_use_closed_games_on_untested_setups_without_outcomes(self):
        path, ledger = self.prepare_follow_up("running")
        assignment = path.parent / "assignment"
        assignment.mkdir()
        with closing(sqlite3.connect(ledger)) as study, study:
            study.executescript("""
                INSERT INTO proposals VALUES(1,'setup-a','{"family":"peaceful-market"}'),
                    (2,'setup-b','{"family":"commodity-pay-now"}');
                INSERT INTO trials VALUES(1,'retire',1,'discovery','pack','release',1,1),
                    (2,'retire',2,'discovery','pack','release',2,1),(3,NULL,NULL,'discovery','pack','release',1,1);
            """)
            receipt = dict(game={"seat": 0}, market=False, version="hard", rule={}, controlDigest="abc", candidate=1)
            study.executemany("INSERT INTO pairs VALUES(?,0,?)", [(i, json.dumps(receipt)) for i in (1, 2, 3)])
        investigators.replay_examples(ledger.parent, assignment, self.prepared_queue(), "commodities")
        examples = json.loads((assignment / "fixtures.json").read_text())
        self.assertEqual([row["sourceTrial"] for row in examples], [1])
        self.assertEqual(examples[0]["untestedFamilies"], ["commodity-pay-now"])
        self.assertNotIn("candidate", str(examples[0]))

    def test_parallel_mode_leaves_discovery_to_its_own_jobs_and_pauses_when_stocked(self):
        path = self.enable_parallel()
        with patch.object(checkpoints, "run") as run, patch.object(investigators.paired_bridge, "prepare_queue",
                return_value=self.prepared_queue(range(5))) as prepare:
            checkpoints.follow_up(self.db, path, "original", datetime.fromisoformat(self.when))
            prepare.assert_not_called()
            investigators.investigate(path, "turn-order")
            run.assert_not_called()

    def test_investigator_jobs_have_independent_labels_and_explicit_strategy_assignments(self):
        path = Path(self.db.execute("PRAGMA database_list").fetchone()["file"])
        output = path.parent / "launch"
        schedule.prepare(path, None, output, investigators_only=True)
        jobs = [plistlib.loads(file.read_bytes()) for file in output.glob("*-investigate-*.plist")]
        self.assertEqual({job["ProgramArguments"][-1] for job in jobs}, set(investigators.STRATEGIES))
        self.assertEqual(len({job["Label"] for job in jobs}), len(investigators.STRATEGIES))
        self.assertTrue(all(job["RunAtLoad"] and job["StartInterval"] == 60 for job in jobs))
        self.assertTrue(all(job["ProcessType"] == "Standard" for job in jobs))
        scanner = plistlib.loads((output / "dev.aragos.aor.agent-strategy-prescreen.plist").read_bytes())
        self.assertEqual(scanner["StartInterval"], 30)
        self.assertIn("prescreen", scanner["ProgramArguments"])

    def test_new_sessions_share_the_running_campaign_and_quiet_checkpoint(self):
        settings = self.prepare_email()
        gmail = Mock()
        gmail.send.return_value = "accepted"
        email_reports.send_pending(self.db, settings, gmail)
        slot = settings["first_slot"]
        self.db.execute("""INSERT INTO deliveries VALUES('original',?,'daily research','slot',NULL,'ready')""", (slot,))
        path = Path(self.db.execute("PRAGMA database_list").fetchone()["file"])

        def research(command, **_):
            destination = Path(command[command.index("--output-last-message") + 1])
            destination.write_text("Recorded the new experiment in the notebook.")

        with patch.object(checkpoints.delivery, "prepare"), patch.object(checkpoints.delivery, "check") as old_chat, \
                patch.object(checkpoints.subprocess, "check_output", return_value="/project/.git"), \
                patch.object(checkpoints.subprocess, "run", side_effect=research) as researcher:
            checkpoints.check(path, "original")
            checkpoints.check(path, "original")
        old_chat.assert_not_called()
        researcher.assert_called_once()
        self.assertTrue((path.parent / "checkpoints" / "2026-12-04T02Z.md").is_file())
