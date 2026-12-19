"""Run the twice-daily investigation separately from its verified email delivery."""
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
import sqlite3
from pathlib import Path
import subprocess

from . import delivery, email_reports, paired_bridge, store
from .referee import ROOT


def check(path, original_thread):
    with closing(store.connect(path)) as db:
        settings = email_reports.route(db)
        if not settings or not settings["activated"]:
            return delivery.check(path, original_thread)
        with path.with_suffix(".checkpoint.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            now = datetime.now(timezone.utc)
            delivery.prepare(db, original_thread, now)
            # Reuse the original receipts so a checkpoint already run from chat is not run again.
            pending = db.execute("""SELECT * FROM deliveries WHERE thread=? AND slot GLOB '2*'
                                    AND state IN ('ready','researching') ORDER BY slot""",
                                 (original_thread,)).fetchall()
            for row in pending:
                run(db, path, row)
            if not pending:
                follow_up(db, path, original_thread, now)


def follow_up(db, path, thread, now):
    """Use the existing private checkpoint runner when discovery or release work needs an owner."""
    if paired_bridge.refill(path, db, thread, now, private_checkpoint):
        return
    marker = paired_bridge.marker(path)
    if not marker:
        return
    home = Path(marker["home"])
    config = home / "schedule.json"
    schedule = json.loads(config.read_text()) if config.is_file() else {}
    if not schedule.get("automaticFollowUp"):
        return
    with closing(sqlite3.connect((home / "research.sqlite3").as_uri() + "?mode=ro", uri=True)) as study:
        lead = study.execute("""
            SELECT t.id,COALESCE((SELECT status FROM dispositions WHERE trial=t.id
                                 ORDER BY time DESC LIMIT 1),'awaiting-qualification') AS current
            FROM trials t WHERE verdict='qualification-lead' AND current IN
                ('awaiting-qualification','qualifying','qualified')
            ORDER BY current='qualified' DESC,t.closed LIMIT 1""").fetchone()
        worker = study.execute("SELECT state FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
    thread = "private-campaign-followup:" + thread
    hour = now.strftime("%Y-%m-%dT%HZ")
    if lead:
        body = (f"Resume trial {lead[0]} ({lead[1]}) from its latest evidence. Check existing "
                "qualification receipts, branch, PR, CI and deployed revision before acting. "
                "The owner authorized publishing qualified candidates to github.com/aragos/aor via "
                "a focused feature branch, PR, verified main and fast-forward release. Complete the "
                "independent qualification, browser parity, save continuity, exact-commit CI and live "
                "checks before recording released. Resolve recoverable failures and resume existing work.")
        if private_checkpoint(db, path, thread, "campaign-" + hour, body):
            return

    if schedule.get("parallelDiscovery"):
        return
    if not worker or worker[0] not in {"running", "screened-no-change", "awaiting-new-hypothesis"}:
        return
    queue = paired_bridge.prepare_queue(marker)
    if not queue["runtime"]:
        return
    ready = len(queue["ready"])
    target = queue["target"]
    if ready > queue["refillAt"] or ready + len(queue["pending"]) >= target:
        return
    # A consumed discovery can trigger another refill this hour. With no progress, retry hourly.
    slot = f"campaign-refill-{hour}-{queue['runtime']}-{queue['lastDiscovery']}"
    body = (f"There are {ready} prescreened discoveries waiting. Prepare a batch of "
            f"{target - ready} additional distinct candidates for the active release during simulation. "
            "Play matched seat-level continuations of a real decision using the seat's own information. "
            "Record the outcome and counterplay in the notebook. Choose hypotheses with distinct reasons "
            "to expect a different result, including bid-dependent access or retention when the play supports it. "
            "Submit each as soon as it is ready and use prepare-queue to check it. Replace failed screens "
            "where the evidence supports an alternative. Report the IDs that passed or started, and any "
            "remaining shortfall. Keep open trials on their frozen seeds.")
    if private_checkpoint(db, path, thread, slot, body):
        paired_bridge.prepare_queue(marker)


def private_checkpoint(db, path, thread, slot, body, *, guidance=None):
    db.execute("""INSERT OR IGNORE INTO deliveries(thread,slot,body,client_id) VALUES(?,?,?,?)""",
               (thread, slot, body, slot))
    row = db.execute("SELECT * FROM deliveries WHERE thread=? AND slot=?", (thread, slot)).fetchone()
    if row["state"] == "completed":
        return False
    run(db, path, row, guidance=guidance)
    return True


def run(db, path, row, *, guidance=None):
    directory = path.parent / "checkpoints"
    directory.mkdir(exist_ok=True, mode=0o700)
    name = row["slot"] if row["slot"].startswith("campaign-") else row["slot"][:13] + "Z"
    result = directory / (name + ".md")
    if not result.exists():
        db.execute("UPDATE deliveries SET state='researching' WHERE thread=? AND slot=?", (row["thread"], row["slot"]))
        work = result.with_suffix(".partial")
        project_git = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                              cwd=ROOT, text=True).strip()
        prompt = ("Run the scheduled AoR strategy investigation checkpoint for " + row["slot"] + ". "
                  + (guidance or delivery.research_instructions(path)) + " Read the local HANDOFF.md beside the database "
                  "if present. Check the notebook for work already completed for this window. Record new "
                  "evidence and follow-up instructions in the shared study. Give a concise private work "
                  "record as your last message. The email service handles all user notifications.\n\n"
                  + row["body"])
        subprocess.run(["codex", "--no-daemon", "-C", str(ROOT), "exec", "--ephemeral", "--approve-for-me",
                        "--add-dir", str(Path(project_git).parent), "--add-dir", str(path.parent),
                        "-m", "gpt-6.2-astra", "--output-last-message", str(work), "-"],
                       cwd=ROOT, input=prompt, text=True, stdout=subprocess.DEVNULL, check=True)
        if not work.is_file() or not work.stat().st_size:
            raise RuntimeError("The research checkpoint finished without writing its work record")
        work.replace(result)
    db.execute("UPDATE deliveries SET state='completed' WHERE thread=? AND slot=?", (row["thread"], row["slot"]))
