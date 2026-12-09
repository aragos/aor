"""Bounded post-discovery replay reviews. Only frozen rule specifications enter the worker."""

import argparse
from contextlib import closing
from datetime import date
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import runtime

MODEL = "gpt-6.2-astra"
MAX_POSITIONS = 20
MAX_FORKS = 6
DAILY_REVIEWS = 2
DAY = 86400
MODEL_PRIORITY = 2
PILOT_PER_ARM = 4


def write_json(path, data):
    draft = path.with_suffix(".partial")
    draft.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    draft.replace(path)


def connect_readonly(home):
    db = sqlite3.connect((home / "research.sqlite3").as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def select_reviews(db, config, directory):
    seeded = config["seedTrials"]
    return [
        row for row in db.execute(
            """SELECT t.*,p.setup,p.rule,p.rationale FROM trials t JOIN proposals p ON p.id=t.proposal
               WHERE t.stage='discovery' AND t.closed IS NOT NULL
                 AND (t.closed>=? OR t.id IN (SELECT value FROM json_each(?)))
               ORDER BY json_extract(p.rule,'$.family')='payout-return-floor' DESC,
                        t.id NOT IN (SELECT value FROM json_each(?)),
                        t.verdict='advance' DESC, t.closed DESC""",
            (config["started"], json.dumps(seeded), json.dumps(seeded)),
        )
        if not (directory / f"trial-{row['id']}.json").exists()
    ]


def representative_deals(db, trial):
    # Stratify by intervention and outcome sign, then use evenly spaced examples from each group.
    groups = {}
    for row in db.execute("SELECT idx,receipt FROM pairs WHERE trial=? ORDER BY idx", (trial,)):
        receipt = json.loads(row["receipt"])
        sign = (receipt["candidate"] > receipt["control"]) - (
            receipt["candidate"] < receipt["control"]
        )
        groups.setdefault((receipt["first"] is not None, sign), []).append((row["idx"], receipt))
    picked = []
    for offset in (0, 1, 2, 3):
        for key in sorted(groups, reverse=True):
            deals = groups[key]
            if offset < len(deals):
                index = offset * len(deals) // 4
                picked.append(deals[index])
    return list(dict(picked).items())[:8]


def arena_receipts(pack, manifest, requests):
    classpath = os.pathsep.join((str(pack / "classes"), str(pack / "lib/*")))
    completed = subprocess.run(
        [manifest["java"], "-Xmx384m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
         "-cp", classpath, "ReviewReplay", str(pack / "assets")],
        input="".join(json.dumps(request) + "\n" for request in requests),
        capture_output=True, text=True, check=True, timeout=60 * len(requests) + 30,
    )
    results = [json.loads(line) for line in completed.stdout.splitlines()]
    if len(results) != len(requests):
        raise ValueError("The replay adapter must return one receipt per request.")
    return results


def read_array(raw):
    value = json.loads(raw)
    if not isinstance(value, list):
        raise ValueError("The model array must contain a JSON list.")
    return value


def analyze(db, home, trial, infer):
    pack, manifest = runtime.manifest(home, trial["release"], trial["runtime"])
    # Older rolls are reused with the analysis adapter from the active pack only if both use
    # the identical arena and release libraries. Digests below verify the actual replay.
    if not (pack / "classes/ReviewReplay.class").is_file():
        analysis_pack, analysis_manifest = runtime.manifest(home, trial["release"])
        for filename, digest in manifest["files"].items():
            if (filename.startswith("lib/") or filename.startswith("classes/CampaignArena")
                    or filename.startswith("classes/ReleasedHard")
                    or filename.startswith("classes/FourPlayerPlan")):
                if analysis_manifest["files"].get(filename) != digest:
                    raise ValueError("The replay adapter would use a different released arena.")
        pack = analysis_pack
        manifest = analysis_manifest
    deals = representative_deals(db, trial["id"])
    requests = {
        idx: {key: receipt[key] for key in ("game", "market", "rule", "version")}
        for idx, receipt in deals
    }
    controls = arena_receipts(pack, manifest, list(requests.values()))
    positions = {}
    for (index, original), control in zip(deals, controls):
        if (control["control"]["digest"] != original["controlDigest"]
                or control["control"].get("discussionDigest") != original.get("controlDiscussionDigest")):
            raise ValueError("The closed deal did not reproduce its incumbent replay digest.")
        for detail in control["positions"]:
            if len(positions) == MAX_POSITIONS:
                break
            positions[f"{index}/{detail['ordinal']}"] = (index, detail, control["control"])

    setup = json.loads(trial["setup"])
    rule = json.loads(trial["rule"])
    first = infer(MODEL, """You are the acting seat at each separate Age of Renaissance position.
Use only the seat-visible facts in each position. Recommend up to six single-action alternatives
that differ from Hard. Prioritize choices that distinguish why the current rule is inert from
choices that could change first-place share. Return choices as a JSON list encoded as a string,
each entry containing only position and command, using the exact offered command. Also return
a short diagnosis. A market is valuable if it changes income, payout, or the race for a card.
A tied first splits the win. Stabilization still has to be paid.""",
        {"setup": setup, "testedRule": rule,
         "positions": {key: detail for key, (_, detail, _) in positions.items()}},
        ("choices", "diagnosis"))
    selected = {}
    for choice in read_array(first["choices"]):
        if not isinstance(choice, dict):
            continue
        key, command = choice.get("position"), choice.get("command")
        if not isinstance(key, str) or key not in positions or key in selected:
            continue
        index, detail, control = positions[key]
        if command in detail["options"] and command != detail["hard"]:
            selected[key] = (index, detail, control, command)
        if len(selected) == MAX_FORKS:
            break
    overrides = [
        dict(requests[index], override={"ordinal": detail["ordinal"], "command": command,
                                        "hard": detail["hard"]})
        for index, detail, _, command in selected.values()
    ]
    forks = arena_receipts(pack, manifest, overrides) if overrides else []
    tests = [
        {"position": key, "hard": detail["hard"], "alternative": command,
         "control": control, "fork": fork}
        for (key, (_, detail, control, command)), fork in zip(selected.items(), forks)
    ]
    already = [
        json.loads(row[0]) for row in db.execute("SELECT rule FROM proposals WHERE setup=?", (trial["setup"],))
    ]
    second = infer(MODEL, """Review the closed study and the completed single-action continuations.
Describe observed evidence and a failure case. Suggest at most one executable follow-up on this
same setup, supported by a cited position. Return rule as a JSON object encoded as a string, or
the string null when no follow-up is justified. Use the same decision type. At an optional-card
decision you may reverse direction: cash-card-surplus buys when Hard passes and enough money would
remain after stabilization; card-cash-reserve passes when Hard buys and too little money would
remain. Keep keys family and threshold (dollars 1–300 or an attack success threshold of 1–100 percent for the two expansion rules). Optional
keys: epoch (1–3, only act in that epoch) and, for peaceful-market only,
minIncomeGain (0–30, minimum immediate extra income of the alternative market). For an agreement,
use only payout-return-floor and threshold; the offered return band uses the displayed frozen scale.
Any unexplored
mechanism outside this vocabulary belongs in the finding. Never infer strength from these selected
positions; new deals and independent replication decide that.""",
        {"setup": setup, "testedRule": rule, "closedStats": json.loads(trial["stats"]),
         "diagnosis": first["diagnosis"], "forks": tests, "alreadyProposed": already,
         "positions": {key: detail for key, (_, detail, _) in positions.items()}},
        ("rule", "rationale", "finding", "counter"))
    from ongoing import validate_rule

    followup = json.loads(second["rule"])
    card_rules = ("cash-card-surplus", "card-cash-reserve")
    allowed = card_rules if rule["family"] in card_rules else (rule["family"],)
    if not isinstance(followup, dict) or followup in already or followup.get("family") not in allowed:
        followup = None
    witnessed = 0
    if followup is not None:
        try:
            validate_rule(followup)
        except ValueError:
            followup = None
        if followup is not None:
            followup_controls = arena_receipts(
                pack, manifest, [dict(request, rule=followup) for request in requests.values()]
            )
            for replay, original in zip(followup_controls, controls):
                if replay["control"] != original["control"]:
                    raise ValueError("The follow-up probe changed the baseline replay.")
                witnessed += any(position["hard"] != position["candidate"]
                                 for position in replay["positions"])
    return {"trial": trial["id"], "release": trial["release"], "runtime": trial["runtime"],
            "setup": setup, "model": MODEL, "sourceStats": json.loads(trial["stats"]),
            "positions": len(positions), "forks": tests, "diagnosis": first["diagnosis"],
            "finding": second["finding"], "counter": second["counter"],
            "rationale": second["rationale"], "suggestedRule": followup,
            "witnessedDeals": witnessed, "proposal": followup if witnessed else None}


def publish(home, result):
    if result["proposal"] is None:
        return
    path = home / "inbox" / f"model-review-{result['trial']}.json"
    if any(path.with_suffix(suffix).exists() for suffix in (".json", ".accepted", ".rejected")):
        return
    write_json(path, {"rule": result["proposal"], "setup": result["setup"],
                      "rationale": result["rationale"], "reviewTrial": result["trial"]})


def work(home):
    directory = home / "model-review"
    config = json.loads((directory / "config.json").read_text())
    if time.time() >= config["started"] + 7 * DAY and not config.get("continueAfterPilot", False):
        return
    sys.path.insert(0, config["legacyCheckout"])
    from scripts.strategy_lab.players import infer

    with (directory / "review.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        for path in directory.glob("trial-*.json"):
            publish(home, json.loads(path.read_text()))
        budget = directory / (date.today().isoformat() + ".json")
        used = json.loads(budget.read_text()) if budget.is_file() else []
        daily_reviews = config.get("dailyReviews", DAILY_REVIEWS)
        if type(daily_reviews) is not int or not 1 <= daily_reviews <= 4:
            raise ValueError("The campaign requires one through four model reviews per day.")
        if len(used) >= daily_reviews:
            return
        with closing(connect_readonly(home)) as db:
            reviews = [row for row in select_reviews(db, config, directory) if row["id"] not in used]
            if not reviews:
                return
            trial = reviews[0]
            print(f"Reviewing closed discovery trial {trial['id']}.", flush=True)
            used.append(trial["id"])
            write_json(budget, used)
            model_seconds = 0.0

            def timed_infer(*args):
                nonlocal model_seconds
                signature = hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()
                saved = directory / f"inference-{trial['id']}-{signature}.json"
                if saved.is_file():
                    return json.loads(saved.read_text())
                start = time.monotonic()
                try:
                    response = infer(*args)
                    write_json(saved, response)
                    return response
                finally:
                    model_seconds += time.monotonic() - start

            try:
                result = analyze(db, home, trial, timed_infer)
                result["modelSeconds"] = round(model_seconds)
                result["completed"] = time.time()
                write_json(directory / f"trial-{trial['id']}.json", result)
                publish(home, result)
                print(
                    f"Trial {trial['id']}: {result['positions']} positions, {len(result['forks'])} continuations, "
                    f"{result['witnessedDeals']} deals with a follow-up intervention.",
                    flush=True,
                )
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                write_json(directory / f"error-{trial['id']}-{budget.stem}.json", {
                    "trial": trial["id"], "error": str(exc), "completed": time.time(),
                    "modelSeconds": round(model_seconds),
                })
                raise


def active_pilot(home):
    path = home / "model-review/config.json"
    if path.is_file():
        config = json.loads(path.read_text())
        if config["started"] <= time.time() < config["started"] + 7 * DAY:
            return config
    return None


def inbox_priority(home, path, payload):
    if "reviewTrial" not in payload:
        return 1
    trial = payload["reviewTrial"]
    if type(trial) is not int or path.name != f"model-review-{trial}.json":
        raise ValueError("A model proposal requires the matching review receipt")
    receipt = home / "model-review" / f"trial-{trial}.json"
    if not receipt.is_file():
        raise ValueError("The model review receipt does not exist")
    review = json.loads(receipt.read_text())
    if (review["proposal"], review["setup"], review["rationale"]) != (
            payload["rule"], payload["setup"], payload["rationale"]):
        raise ValueError("The proposal differs from its model review receipt")
    return MODEL_PRIORITY


def order_pilot(db, eligible, pilot):
    counts = dict(db.execute(
        """SELECT p.priority,COUNT(*) FROM trials t JOIN proposals p ON p.id=t.proposal
           WHERE t.stage='discovery' AND t.created>=? AND p.priority IN (0,2) GROUP BY p.priority""",
        (pilot["started"],),
    ))
    model = counts.get(MODEL_PRIORITY, 0)
    baseline = counts.get(0, 0)
    if model >= PILOT_PER_ARM:
        return [row for row in eligible if row["priority"] != MODEL_PRIORITY]
    favored = MODEL_PRIORITY if model <= baseline else 0
    # Preserve human proposals. When the model has no candidate, the worker can continue.
    return sorted(eligible, key=lambda row: (
        -1 if row["priority"] == 1 else 0 if row["priority"] == favored else 1
    ))


def summary(home, cutoff):
    if not (home / "model-review/config.json").is_file():
        return ""
    status = pilot_status(home, cutoff)
    if status is None:
        return ""
    model, baseline = (status["arms"][label] for label in ("model", "built-in"))
    count = status["reviews"]
    report = (f"The campaign completed {count} model {'review' if count == 1 else 'reviews'} and "
              f"{status['forks']} replay continuations.")
    if model["closed"] or baseline["closed"]:
        report += (f" Model proposals advanced {model['advanced']} of {model['closed']} closed "
                   f"discoveries, and built-ins advanced {baseline['advanced']} of {baseline['closed']}.")
    latest = status["latestReview"]
    if latest:
        report += f" Latest review, trial {latest['trial']}. {latest['finding']}"
    return report


def pilot_status(home, cutoff=None):
    directory = home / "model-review"
    config = json.loads((directory / "config.json").read_text())
    cutoff = time.time() if cutoff is None else cutoff
    if cutoff < config["started"]:
        return None
    rows = [row for path in sorted(directory.glob("trial-*.json"))
            if (row := json.loads(path.read_text()))["completed"] <= cutoff]
    with closing(connect_readonly(home)) as db:
        arms = {}
        for label, priority in (("model", MODEL_PRIORITY), ("built-in", 0)):
            ids = db.execute(
                """SELECT t.id,CASE WHEN t.closed<=? THEN t.verdict END verdict,
                   CASE WHEN t.closed<=? THEN t.stats END stats,
                   s.specification,
                   (SELECT r.verdict FROM trials r WHERE r.proposal=t.proposal AND r.release=t.release
                    AND r.stage='replication' AND r.closed<=?) replication,
                   (SELECT COUNT(*) FROM pairs b WHERE b.trial=t.id AND b.completed<=?) pairs
                   FROM trials t JOIN proposals p ON p.id=t.proposal JOIN protocols s ON s.trial=t.id
                   WHERE t.stage='discovery' AND p.priority=? AND t.created>=? AND t.created<?
                   ORDER BY t.created LIMIT ?""",
                (cutoff, cutoff, cutoff, cutoff, priority, config["started"],
                 min(cutoff, config["started"] + 7 * DAY), PILOT_PER_ARM),
            ).fetchall()
            arms[label] = {"trialIds": [row["id"] for row in ids],
                           "pairs": sum(row["pairs"] for row in ids),
                           "closed": sum(row["verdict"] is not None for row in ids),
                           "interventionGate": sum(row["stats"] is not None and
                               json.loads(row["stats"])["actual_interventions"] >=
                               json.loads(row["specification"])["discovery_changes"] for row in ids),
                           "advanced": sum(row["verdict"] == "advance" for row in ids),
                           "replicated": sum(row["replication"] == "qualification-lead" for row in ids)}
    errors = [row for path in directory.glob("error-*.json")
              if (row := json.loads(path.read_text()))["completed"] <= cutoff]
    latest = max(rows, key=lambda row: row["completed"], default=None)
    return {"arms": arms, "reviews": len(rows), "modelSessionSeconds": sum(
        row["modelSeconds"] for row in [*rows, *errors]), "forks": sum(len(row["forks"]) for row in rows),
        "errors": len(errors), "latestReview": (
            {"trial": latest["trial"], "finding": latest["finding"]} if latest else None
        )}


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("action", choices=("work", "status"))
    args = parser.parse_args()
    if args.action == "work":
        work(args.home.resolve())
    else:
        print(json.dumps(pilot_status(args.home.resolve()), indent=2))
