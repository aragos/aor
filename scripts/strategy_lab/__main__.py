"""Local Age of Renaissance strategy research."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys

from . import campaign, reports, store
from .referee import Referee


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=Path(".aor-training/strategy-lab/campaign.sqlite3"))
    sub = p.add_subparsers(dest="op", required=True)
    new = sub.add_parser("new", help="Create a synthetic game")
    new.add_argument("game")
    new.add_argument("--players", type=int, choices=range(3, 7), required=True)
    new.add_argument("--seed", type=int)
    new.add_argument("--option", action="append", default=[], metavar="KEY=VALUE")
    imp = sub.add_parser("import-prefix", help="Copy a recorded decision prefix from a local operational export")
    imp.add_argument("game")
    imp.add_argument("file", type=Path)
    imp.add_argument("--id", required=True)
    imp.add_argument("--entries", required=True, type=int)
    imp.add_argument("--seed", type=int)
    fork = sub.add_parser("fork", help="Start another line at a committed decision boundary")
    fork.add_argument("source")
    fork.add_argument("cursor", type=int)
    fork.add_argument("game")
    view = sub.add_parser("view", help="Print one acting seat's packet and private plan")
    view.add_argument("game")
    view.add_argument("seat")
    view.add_argument("--full", action="store_true")
    move = sub.add_parser("move", help="Submit a seat decision at the observed cursor")
    move.add_argument("game")
    move.add_argument("cursor", type=int)
    move.add_argument("seat")
    move.add_argument("command")
    move.add_argument("--plan", default="")
    stat = sub.add_parser("status", help="Print public game and pending-seat status")
    stat.add_argument("game")
    brief = sub.add_parser("brief", help="Give one model seat a research question for its next decision")
    brief.add_argument("game")
    brief.add_argument("seat")
    brief.add_argument("instruction")
    note = sub.add_parser("note", help="Append a strategy finding or revision of an earlier topic")
    note.add_argument("game")
    note.add_argument("cursor", type=int)
    note.add_argument("topic")
    note.add_argument("--status", choices=("hypothesis","supported","mixed","refuted"), default="hypothesis")
    for key in ("cue", "plan", "counter", "evidence", "next-test"):
        note.add_argument("--" + key, required=True)
    note.add_argument("--question", default="")
    sub.add_parser("notebook", help="Show the recorded evidence in order")
    report = sub.add_parser("report", help="Render the most recent completed New York reporting window")
    report.add_argument("--at", type=datetime.fromisoformat)
    report.add_argument("--live", action="store_true", help="Show this half-day's progress so far")
    work = sub.add_parser("work", help="Run a bounded batch of agent moves or a completed-game review")
    work.add_argument("--steps", type=int, default=12)
    return p, p.parse_args()


def main():
    os.umask(0o077)
    parser, args = arguments()
    if args.op == "work":
        if args.steps < 1:
            parser.error("--steps must be positive")
        campaign.work(args.db, args.steps)
        return
    with closing(store.connect(args.db)) as db, closing(Referee()) as ref:
        if args.op == "new":
            result = store.new_game(db, ref, args.game, args.players, args.seed,
                                    dict(pair.split("=", 1) for pair in args.option))
        elif args.op == "import-prefix":
            data = json.loads(args.file.read_text(encoding="utf-8"))
            logs = data.get("games", [data])
            matches = [log for log in logs if log["id"] == args.id]
            if len(matches) != 1 or not 0 < args.entries <= len(matches[0]["entries"]):
                parser.error("Select one exported game and a positive entry count within its log")
            log = matches[0]
            prefix = (log["header"], log["entries"][:args.entries])
            result = store.new_game(db, ref, args.game, None, args.seed, prefix=prefix)
        elif args.op == "fork":
            result = store.fork(db, args.source, args.cursor, args.game)
        elif args.op == "view":
            result = store.seat_packet(db, ref, args.game, args.seat, args.full)
        elif args.op == "move":
            result = store.move(db, ref, args.game, args.cursor, args.seat, args.command, args.plan, "manual")
        elif args.op == "status":
            result = store.position(db, args.game)
            answered = store.pending(db, args.game, result["cursor"])
            result["awaiting"] = [s for s in result["actors"] if s not in answered]
        elif args.op == "brief":
            store.position(db, args.game)
            settings = campaign.roster(db, args.game).get(args.seat)
            if not settings or settings[0] == campaign.HARD or not args.instruction.strip():
                parser.error("Choose a model-controlled seat and a nonempty instruction")
            db.execute("UPDATE seats SET brief=? WHERE game=? AND seat=?",
                       (args.instruction, args.game, args.seat))
            return
        elif args.op == "note":
            store.note(db, args.game, args.cursor, args.topic, args.status, args.cue, args.plan, args.counter,
                       args.evidence, args.next_test, args.question)
            return
        elif args.op == "notebook":
            result = [dict(r) for r in db.execute("SELECT * FROM lessons ORDER BY id")]
        elif args.op == "report":
            print(reports.report(db, args.at or datetime.now(timezone.utc), args.live))
            return
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, sqlite3.Error, OSError) as err:
        print(err, file=sys.stderr)
        sys.exit(1)
