"""Enroll a new opt-in table and record its outcome locally after its seat count qualifies."""

import argparse
import json
import secrets
import sqlite3
import tempfile
from pathlib import Path

from bundle import save, sha, verified


def release_pair(state, identity, plan, count):
    path = state / "live/status.json"
    if not path.is_file():
        raise ValueError("Human enrollment opens after the live campaign qualifies this table size.")
    live = json.loads(path.read_bytes())
    record = live["counts"][str(count)]["decisions"]
    sealed = record.get("sealed", {})
    if live["bundle"] != identity or live["rehearsal"] or not sealed.get("eligibleForHumanPlaytest"):
        raise ValueError("This table size has no qualified human playtest challenger.")
    candidate = sealed["candidate"]
    frozen = record["confirm"]["sealedRegistration"]
    challenger = f"feedback-{count}-" + frozen["candidateSha256"]
    return candidate, {"release": (plan["releasePolicy"], frozen["releaseSha256"]),
                       "challenger": (challenger, frozen["candidateSha256"])}, sealed


def export(state, identity, plan, count, destination):
    candidate, policies, sealed = release_pair(state, identity, plan, count)
    data = (state / "bundle/assets" / f"{count}-{candidate}.json").read_bytes()
    version, digest = policies["challenger"]
    if sha(data) != digest:
        raise ValueError("The candidate asset differs from the sealed registration.")
    if destination.exists():
        raise ValueError("Choose a new playtest package directory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        package = Path(scratch) / "playtest"
        package.mkdir()
        asset = Path("web/public/assets/automata") / version / "model.json"
        (package / asset.parent).mkdir(parents=True)
        (package / asset).write_bytes(data)
        registry = package / "server/src/main/resources/automata-playtests"
        registry.mkdir(parents=True)
        save(registry / (version + ".json"), dict(seats=count, policyVersion=version, sha256=digest))
        save(package / "registration.json", dict(bundle=identity, seats=count, policyVersion=version,
             sha256=digest, market=True, asset=str(asset), releaseRevision=plan["release"],
             incumbentPolicy=policies["release"][0], incumbentSha256=policies["release"][1], sealed=sealed))
        package.rename(destination)


def assign(db, state, identity, plan, table, participant, count):
    previous = db.execute("SELECT participant,count,policy FROM enrollment WHERE game=?", (table,)).fetchone()
    if previous:
        if previous[:2] != (participant, count):
            raise ValueError("An existing enrollment has a different participant or table size.")
        return previous[2]
    _, policies, _ = release_pair(state, identity, plan, count)
    prior = db.execute("SELECT arm FROM enrollment WHERE participant=? AND count=? AND bundle=? ORDER BY rowid",
                       (participant, count, identity)).fetchall()
    arm = secrets.choice(list(policies)) if len(prior) % 2 == 0 else (
        "challenger" if prior[-1][0] == "release" else "release")
    policy, digest = policies[arm]
    db.execute("INSERT INTO enrollment(game,participant,count,bundle,arm,policy,asset) VALUES(?,?,?,?,?,?,?)",
               (table, participant, count, identity, arm, policy, digest))
    return policy


def outcome(db, game, policy, share):
    row = db.execute("SELECT policy,status,humanShare FROM enrollment WHERE game=?", (game,)).fetchone()
    if row is None or row[0] != policy:
        raise ValueError("The observed controller version must match the enrolled table.")
    status = "abandoned" if share is None else "finished"
    if row[1] != "open" and (row[1], row[2]) != (status, share):
        raise ValueError("A recorded terminal result cannot be replaced.")
    db.execute("UPDATE enrollment SET status=?,humanShare=? WHERE game=?", (status, share, game))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    handoff = actions.add_parser("export")
    handoff.add_argument("--seats", type=int, choices=(4, 5, 6), required=True)
    handoff.add_argument("--destination", type=Path, required=True)
    enrollment = actions.add_parser("assign")
    enrollment.add_argument("--participant", required=True, help="Stable opaque playtester label")
    enrollment.add_argument("--table", required=True, help="Unique new table label")
    enrollment.add_argument("--seats", type=int, choices=(4, 5, 6), required=True)
    finish = actions.add_parser("record")
    finish.add_argument("--table", required=True)
    finish.add_argument("--policy", required=True, help="Controller observed on the table")
    result = finish.add_mutually_exclusive_group(required=True)
    result.add_argument("--human-win-share", type=float)
    result.add_argument("--abandoned", action="store_true")
    actions.add_parser("report")
    args = parser.parse_args()
    identity, plan = verified(args.run / "bundle")
    if args.action == "export":
        export(args.run, identity, plan, args.seats, args.destination)
        return
    with sqlite3.connect(args.run / "playtest.sqlite") as db:
        db.execute("""CREATE TABLE IF NOT EXISTS enrollment(game TEXT PRIMARY KEY,participant TEXT NOT NULL,
            count INTEGER NOT NULL,bundle TEXT NOT NULL,arm TEXT NOT NULL,policy TEXT NOT NULL,asset TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',humanShare REAL)""")
        db.execute("BEGIN IMMEDIATE")
        if args.action == "assign":
            print(assign(db, args.run, identity, plan, args.table, args.participant, args.seats))
        elif args.action == "record":
            if not args.abandoned and not 0 <= args.human_win_share <= 1:
                raise ValueError("Win share must be between zero and one, inclusive.")
            outcome(db, args.table, args.policy, args.human_win_share)
        else:
            db.row_factory = sqlite3.Row
            rows = db.execute("""SELECT count AS seats, participant, arm, status, COUNT(*) AS games,
                AVG(humanShare) AS humanWinShare FROM enrollment GROUP BY count,participant,arm,status
                ORDER BY count,participant,arm,status""")
            print(json.dumps([dict(row) for row in rows], indent=2))


if __name__ == "__main__":
    main()
