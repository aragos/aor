"""Run the twice-daily investigation separately from its verified email delivery."""
from contextlib import closing
from datetime import datetime, timezone
import fcntl
from pathlib import Path
import subprocess

from . import delivery, email_reports, store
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
            delivery.prepare(db, original_thread, datetime.now(timezone.utc))
            # Reuse the original receipts so a checkpoint already run from chat is not run again.
            pending = db.execute("""SELECT * FROM deliveries WHERE thread=? AND slot GLOB '2*'
                                    AND state IN ('ready','researching') ORDER BY slot""",
                                 (original_thread,)).fetchall()
            for row in pending:
                run(db, path, row)


def run(db, path, row):
    directory = path.parent / "checkpoints"
    directory.mkdir(exist_ok=True, mode=0o700)
    result = directory / (row["slot"][:13] + "Z.md")
    if not result.exists():
        db.execute("UPDATE deliveries SET state='researching' WHERE thread=? AND slot=?", (row["thread"], row["slot"]))
        work = result.with_suffix(".partial")
        project_git = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                              cwd=ROOT, text=True).strip()
        prompt = ("Run the scheduled AoR strategy investigation checkpoint for " + row["slot"] + ". "
                  + delivery.research_instructions(path) + " Read the local HANDOFF.md beside the database "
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
