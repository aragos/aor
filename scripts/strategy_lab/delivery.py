"""Queue the two New York digests in the user's chosen Codex thread, with durable receipts."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import signal
import subprocess
import uuid

from . import reports, store
from .referee import ROOT

OUTBOX = """CREATE TABLE IF NOT EXISTS deliveries(
    thread TEXT NOT NULL, slot TEXT NOT NULL, body TEXT NOT NULL, client_id TEXT NOT NULL,
    queued_id TEXT, state TEXT NOT NULL DEFAULT 'ready', PRIMARY KEY(thread,slot))"""


class Chat:
    def __init__(self):
        self.process = subprocess.Popen(["codex", "--no-daemon", "app-server", "--stdio"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8")
        self.seq = 0
        try:
            self.call("initialize", {"clientInfo": {"name": "aor_reports", "version": "1"},
                                     "capabilities": {"experimentalApi": True}})
            self.send({"method": "initialized", "params": {}})
        except BaseException:
            self.close()
            raise

    def send(self, msg):
        self.process.stdin.write(json.dumps(msg) + "\n")
        self.process.stdin.flush()

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Codex closed the report connection")
        return json.loads(line)

    def call(self, method, params):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params})
        while True:
            reply = self.read()
            if reply.get("id") == self.seq:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']['message']}")
                return reply["result"]

    def queue(self, thread):
        items, cursor = [], None
        while True:
            page = self.call("thread/queue/list", {"threadId": thread, "cursor": cursor})
            items.extend(page["data"])
            cursor = page.get("nextCursor")
            if not cursor:
                return items

    def close(self):
        self.process.stdin.close()
        self.process.terminate()
        self.process.wait(timeout=10)
        self.process.stdout.close()


def prepare(db, thread, at, first_slot=None, *, render=reports.report):
    db.execute(OUTBOX)
    row = db.execute("SELECT MIN(created) FROM games").fetchone()[0]
    if row is None:
        return
    last = db.execute("SELECT MAX(slot) FROM deliveries WHERE thread=? AND slot GLOB '2*'",
                      (thread,)).fetchone()[0]
    anchor = datetime.fromisoformat(last or row)
    slot = reports.window(anchor)[1] + timedelta(hours=12)
    if first_slot is not None:
        enrolled = first_slot.astimezone(reports.EASTERN)
        slot = max(slot, enrolled) if last else enrolled
    while slot <= at:
        key = slot.astimezone(timezone.utc).isoformat()
        identity = str(uuid.uuid5(uuid.NAMESPACE_URL, f"aor:{thread}:{key}"))
        db.execute("""INSERT OR IGNORE INTO deliveries(thread,slot,body,client_id)
                      VALUES(?,?,?,?)""", (thread, key, render(db, slot), identity))
        slot += timedelta(hours=12)


def research_instructions(database):
    from . import paired_bridge
    guidance = paired_bridge.instructions(database)
    if guidance is not None:
        return guidance
    return (f"The research checkout is {ROOT} and the notebook database is {database}. "
            "Use the saved notebook, active seat briefs and user feedback to steer follow-up play. "
            "When a strategy replicates on fresh deals, implement it in a separate feature "
            "worktree and compare it with the current released Hard on held-out deals. "
            "Record each such result in a notebook topic naming the candidate and released Hard, "
            "including the player count, independent deals, comparator version and win outcome. "
            "If the candidate demonstrates improvement and passes the project's qualification, "
            "follow AGENTS.md and docs/deployment.md to release it and verify it live. "
            "The local game worker already owns ongoing play.")


def deliver(db, thread, chat):
    target = chat.call("thread/read", {"threadId": thread, "includeTurns": False})["thread"]["id"]
    if target != thread:
        raise RuntimeError("Codex returned a different reporting thread")
    queued = chat.queue(thread)
    by_client = {item["clientUserMessageId"]: item["id"] for item in queued}
    outstanding = db.execute("""SELECT * FROM deliveries WHERE thread=?
                                AND state IN ('ready','queued') ORDER BY slot""", (thread,)).fetchall()
    for row in outstanding:
        receipt = by_client.get(row["client_id"])
        if not receipt and row["queued_id"]:
            db.execute("UPDATE deliveries SET state='dequeued' WHERE thread=? AND slot=?", (thread,row["slot"]))
            continue
        if not receipt:
            database = db.execute("PRAGMA database_list").fetchone()["file"]
            text = ("Scheduled AoR research checkpoint for this chat. Give the user the digest. "
                    + research_instructions(database) + "\n\n" + row["body"])
            result = chat.call("thread/queue/add", {"threadId":thread, "clientUserMessageId":row["client_id"],
                                                     "input":[{"type":"text","text":text}]})
            receipt = result["queuedSubmission"]["id"]
        db.execute("UPDATE deliveries SET queued_id=?,state='queued' WHERE thread=? AND slot=?",
                   (receipt,thread,row["slot"]))
    # Resume only when this reporter owns a queued item. Another open writer may deliver it first.
    row = db.execute("""SELECT slot,queued_id FROM deliveries WHERE thread=? AND state='queued'
                        ORDER BY slot LIMIT 1""", (thread,)).fetchone()
    if not row:
        return
    try:
        chat.call("thread/resume", {"threadId": thread, "excludeTurns": True})
        reply = chat.call("thread/queue/start", {"threadId":thread, "queuedSubmissionId":row["queued_id"]})
    except RuntimeError as error:
        print(f"Report {row['slot']} is queued; will check again. {error}", flush=True)
        return
    turn_id = reply["turn"]["id"]
    # An accepted research turn can outlive connection setup and queue reconciliation.
    signal.alarm(0)
    while True:
        event = chat.read()
        turn = event.get("params", {}).get("turn", {})
        if event.get("method") == "turn/completed" and turn.get("id") == turn_id:
            state = "completed" if turn.get("status") == "completed" else "dequeued"
            db.execute("UPDATE deliveries SET state=? WHERE thread=? AND slot=?", (state, thread, row["slot"]))
            return


def check(path, thread):
    with closing(store.connect(path)) as db:
        prepare(db, thread, datetime.now(timezone.utc))
        if db.execute("SELECT 1 FROM deliveries WHERE thread=? AND state IN ('ready','queued')",
                      (thread,)).fetchone():
            def timeout(*_):
                raise TimeoutError("Codex report delivery timed out; its receipt will be reconciled")
            prior = signal.signal(signal.SIGALRM, timeout)
            signal.alarm(240)
            try:
                with closing(Chat()) as chat:
                    deliver(db, thread, chat)
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, prior)
