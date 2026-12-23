"""Recompute the qualification decision from completed paired receipts without starting workers."""
import argparse
from contextlib import closing
from itertools import chain
import json
from pathlib import Path
import sqlite3
import sys
import zlib

from freeze import CAMPAIGN, CONTROLLER, digest, manifest, read


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


def completed_rows(db, config, name, plan, offset):
    import design
    import streams

    result = db.execute("SELECT id,plan,completed,summary FROM banks WHERE name=?", (name,))
    bank, frozen, completed, summary = result.fetchone()
    require(json.loads(frozen) == plan and completed == plan["size"] and summary,
            f"Unexpected or unsealed {name} design")
    rows = db.execute("""SELECT idx,result FROM attempts
                         WHERE bank=? AND finished IS NOT NULL ORDER BY idx""", (bank,))
    count = 0
    for idx, payload in rows:
        require(idx == count, f"Duplicate or missing deal {name}/{idx}")
        count += 1
        cell, seat, roster = design.assignment(plan, idx)
        opening = config["cells"][cell]
        result = json.loads(zlib.decompress(payload))
        seed = streams.seed(config, offset + idx)
        design.validate(dict(seed=seed, arms=plan["arms"]), result)
        yield dict(cell=cell, seat=seat, roster=roster, count=opening["count"],
                   withheld=design.withheld(opening), result=result)
    require(count == completed, f"Missing {name} receipts")


def decisions(db, config, root, sha):
    import design
    import evidence
    import program

    settings, started = db.execute("SELECT settings,started FROM campaign WHERE id=1").fetchone()
    limits = {k: design.LIMITS[k] for k in ("qualification", "retry")}
    require(json.loads(settings) == dict(manifest=sha, limits=limits, duration=design.DURATION),
            "The ledger belongs to a different runtime or budget")
    last, attempts, completed = db.execute(
        "SELECT max(finished),count(*),count(finished) FROM attempts").fetchone()
    require(last < started + design.DURATION and 2 * completed <= limits["qualification"]
            and 2 * (attempts - completed) <= limits["retry"], "Time or execution limit exceeded")
    arms = dict(candidate=config["controller"], hard=design.HARD)
    screen = design.plan(design.screen(config), arms)
    decision = evidence.screen(completed_rows(db, config, "screen", screen, 0))
    selected = decision["eligible"]
    final = program.final_plans(config, selected, arms)
    recorded = read(root / "selection.json")
    require(recorded == dict(manifest=sha, eligible=selected, designs=design.fingerprint(final),
                             sizes={key: plan["size"] for key, plan in final.items()}),
            "The selected setups differ from the independent screen")
    names = [name for name, in db.execute("SELECT name FROM banks ORDER BY id")]
    require(names == ["screen", *final], "Unexpected number or order of qualification banks")
    offset = screen["size"]
    banks = []
    for name, plan in final.items():
        banks.append(completed_rows(db, config, name, plan, offset))
        offset += plan["size"]
    return evidence.final(chain.from_iterable(banks))


def verify_routes(root, config, sha, decision):
    import design

    evaluation = read(root / "evaluation.json")
    require(all(evaluation[key] == val for key, val in decision.items()),
            "The final evaluation differs from the completed ledger")
    require(decision["qualified"], "No table size passed qualification")
    cells = [idx for count in decision["qualified"] for idx in decision["counts"][str(count)]["cells"]]
    routes = {str(i): config["cells"][i] for i in cells}
    review = read(root / "review.json")
    candidate = read(root / "candidate.json")
    require(candidate == dict(manifest=sha, digest=CONTROLLER, controller=config["controller"]),
            "The locked candidate differs from the frozen controller")
    require(review == dict(candidate, release=config["release"], qualified=decision["qualified"],
                           transfer=decision["transfer"], evidence=design.fingerprint(evaluation),
                           status="offline review only", fallback="recorded Hard for this setup",
                           routes=routes), "The deployment proposal differs from the verified selection")
    return dict(manifest=sha, release=config["release"], digest=CONTROLLER,
                qualified=decision["qualified"], transfer=decision["transfer"],
                routes=len(routes), review=digest(root / "review.json"))


def audit(root, sha, release):
    require((root / "finished").is_file() and not (root / "stopped").exists()
            and read(root / "status.json")["state"] == "complete",
            "Qualification has not completed successfully")
    config = manifest(root, sha)
    require(not config["smoke"] and config["release"] == release and config["prior"] == CAMPAIGN,
            "The reference must match the intended release and campaign")
    require(all(digest(root / path) == expected for path, expected in config["hashes"].items()),
            "Frozen runtime files have changed")
    require(digest(root / "parity.json") == config["parity"], "Incumbent parity evidence changed")
    receipt = read(root / "verified.json")
    require(receipt["manifest"] == sha and receipt["machines"] and len(receipt["checks"]) == 40,
            "Missing worker verification")
    sys.path.insert(0, str(root / "runtime"))
    import design
    require(config["digest"] == design.fingerprint(config["controller"]) == CONTROLLER,
            "The frozen model changed")
    uri = (root / "ledger.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        decision = decisions(db, config, root, sha)
    return verify_routes(root, config, sha, decision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--manifest", required=True, help="Expected SHA-256 of the fresh manifest")
    parser.add_argument("--release", required=True, help="Expected Git commit used as incumbent")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.run.resolve(), args.manifest, args.release), indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
