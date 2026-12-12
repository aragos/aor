"""Prepare macOS LaunchAgents for the local study, research checkpoints, and report delivery."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import os
import plistlib
import shutil
import sys
from uuid import UUID

from . import checkpoints, delivery, email_reports, investigators, store
from .referee import ROOT


def prepare(db, thread, output, email_only=False, investigators_only=False):
    db = db.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    paths = [str(Path(shutil.which(name) or name).parent) for name in ("codex", "node", "java")]
    env = {"PATH": os.pathsep.join(dict.fromkeys(paths + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"])),
           "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    tasks = {"worker": (["scripts.strategy_lab", "--db", str(db), "work", "--steps", "12"], 120),
             "reports": (["scripts.strategy_lab.schedule", "deliver", "--db", str(db), "--thread", thread], 300)}
    if email_only:
        tasks = {"email": (["scripts.strategy_lab.schedule", "deliver-email", "--db", str(db)], 300)}
    elif investigators_only:
        tasks = {"investigate-" + name: (["scripts.strategy_lab.schedule", "investigate", "--db",
                                          str(db), "--strategy", name], 60) for name in investigators.STRATEGIES}
        tasks["prescreen"] = (["scripts.strategy_lab.schedule", "prescreen", "--db", str(db)], 30)
    for name, (args, interval) in tasks.items():
        label = "dev.aragos.aor.agent-strategy-" + name
        for suffix in (".log", ".err.log"):
            log = db.parent / (name + suffix)
            log.touch(mode=0o600, exist_ok=True)
            log.chmod(0o600)
        job = {"Label": label, "ProgramArguments": [sys.executable, "-m", *args],
               "WorkingDirectory": str(ROOT), "EnvironmentVariables": env,
               "RunAtLoad": True, "StartInterval": interval,
               "ProcessType": "Standard" if investigators_only else "Background",
               "StandardOutPath": str(db.parent / (name + ".log")),
               "StandardErrorPath": str(db.parent / (name + ".err.log")), "Umask": 0o077}
        if name in ("reports", "email"):
            job["StartCalendarInterval"] = [{"Hour": hour, "Minute": 0} for hour in (9, 21)]
        (output / (label + ".plist")).write_bytes(plistlib.dumps(job))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("prepare","deliver","configure-email","deliver-email","email-status",
                                         "prepare-investigators","investigate","prescreen"))
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--thread", type=UUID)
    p.add_argument("--to", dest="recipient")
    p.add_argument("--output", type=Path)
    p.add_argument("--strategy", choices=investigators.STRATEGIES)
    args = p.parse_args()
    if args.operation in ("prepare", "deliver") and args.thread is None:
        p.error("Choose the original Codex reporting thread")
    if args.operation in ("prepare", "configure-email", "prepare-investigators"):
        if args.output is None:
            p.error("Choose an output directory for the LaunchAgent files")
        if args.operation == "configure-email":
            if not args.recipient:
                p.error("Choose a recipient with --to")
            with closing(store.connect(args.db)) as db:
                email_reports.configure(db, args.recipient, datetime.now(timezone.utc))
        prepare(args.db, str(args.thread), args.output, email_only=args.operation == "configure-email",
                investigators_only=args.operation == "prepare-investigators")
    elif args.operation == "investigate":
        if not args.strategy:
            p.error("Choose the assigned strategy")
        investigators.investigate(args.db, args.strategy)
    elif args.operation == "prescreen":
        investigators.prescreen(args.db)
    elif args.operation == "deliver-email":
        try:
            email_reports.check(args.db)
        except email_reports.MailUnavailable as error:
            print(f"Email pending. {error}", flush=True)
    elif args.operation == "email-status":
        with closing(store.connect(args.db)) as db:
            settings = email_reports.route(db)
            if settings is None:
                print("Email delivery has not been configured.")
            else:
                status = "active" if settings["activated"] else "pending first Gmail receipt"
                print(f"Email to {settings['recipient']} is {status}.")
                db.execute(delivery.OUTBOX)
                for row in db.execute("""SELECT slot,state FROM deliveries WHERE thread=?
                                         ORDER BY slot DESC LIMIT 3""", ("mailto:" + settings["recipient"],)):
                    print(row["slot"], row["state"])
    else:
        checkpoints.check(args.db, str(args.thread))


if __name__ == "__main__":
    main()
