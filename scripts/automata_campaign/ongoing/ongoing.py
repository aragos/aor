"""Persistent paired discovery and independent replication for AoR Hard."""

import argparse
from collections import defaultdict
from contextlib import closing
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import sqlite3
from statistics import NormalDist, mean, variance
import subprocess
import time

import model_review
import paired_compute
import runtime

PROTOCOL = {
    "method": "seat-stratified-paired-v1",
    "discovery_pairs": 240,
    "replication_pairs": 1680,
    "gain": 0.01,
    "discovery_changes": 12,
    "replication_changes": 40,
    "replication_confidence": 0.99,
}
DEFAULT_RULES = {
    "card-cash-reserve": (25, 45),
    "cash-card-surplus": (30, 55),
    "commodity-pay-now": (15, 30),
    "peaceful-market": (55, 75),
}
EXPANSION_CARD_RULE = "expansion-card-before-attack"
AGREEMENT_RULE = "payout-return-floor"
SUPPORTED_RULES = set(DEFAULT_RULES) | {EXPANSION_CARD_RULE, AGREEMENT_RULE}
PERCENT_RULES = {"peaceful-market", EXPANSION_CARD_RULE}
SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
 id INTEGER PRIMARY KEY, identity TEXT UNIQUE NOT NULL, rule TEXT NOT NULL, setup TEXT NOT NULL,
 rationale TEXT NOT NULL, priority INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS trials (
 id INTEGER PRIMARY KEY, proposal INTEGER NOT NULL REFERENCES proposals, release TEXT NOT NULL,
 runtime TEXT NOT NULL, version TEXT NOT NULL, stage TEXT NOT NULL, goal INTEGER NOT NULL,
 created REAL NOT NULL, closed REAL, verdict TEXT, stats TEXT,
 UNIQUE(proposal,release,stage));
CREATE TABLE IF NOT EXISTS retests (
 proposal INTEGER NOT NULL REFERENCES proposals, release TEXT NOT NULL, runtime TEXT NOT NULL,
 prior_trial INTEGER NOT NULL REFERENCES trials, requested REAL NOT NULL, reason TEXT NOT NULL,
 evidence TEXT NOT NULL, inputs TEXT NOT NULL, PRIMARY KEY(proposal,release,runtime));
CREATE TABLE IF NOT EXISTS protocols(trial INTEGER PRIMARY KEY REFERENCES trials, specification TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intentions(trial INTEGER NOT NULL REFERENCES trials, idx INTEGER NOT NULL, seed INTEGER UNIQUE NOT NULL, PRIMARY KEY(trial,idx));
CREATE TABLE IF NOT EXISTS pairs (
 trial INTEGER NOT NULL REFERENCES trials, idx INTEGER NOT NULL, seed INTEGER UNIQUE NOT NULL,
 completed REAL NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(trial,idx));
CREATE TABLE IF NOT EXISTS dispositions(trial INTEGER NOT NULL REFERENCES trials, status TEXT NOT NULL, evidence TEXT NOT NULL, time REAL NOT NULL, PRIMARY KEY(trial,time));
CREATE TABLE IF NOT EXISTS events(time REAL NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL);
"""


def wire(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False)


def db_path(home):
    return home / "research.sqlite3"


def connect(home):
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(db_path(home), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    # The first staging build saved the bank size; its eight observed receipts used this exact protocol.
    with db:
        db.execute("INSERT OR IGNORE INTO protocols SELECT id,? FROM trials", (wire(PROTOCOL),))
    return db


def validate_rule(rule):
    if not isinstance(rule, dict) or not {"family", "threshold"} <= rule.keys():
        raise ValueError("A research rule needs a family and threshold")
    family = rule["family"]
    if not isinstance(family, str) or family not in SUPPORTED_RULES:
        raise ValueError("Unrecognized executable rule family")
    limits = {"threshold": (1, 100 if family in PERCENT_RULES else 300)}
    if family != AGREEMENT_RULE:
        limits["epoch"] = (1, 3)
    if family == "peaceful-market":
        limits["minIncomeGain"] = (0, 30)
    for key, value in rule.items():
        if key == "family":
            continue
        if key not in limits or type(value) is not int or not limits[key][0] <= value <= limits[key][1]:
            raise ValueError(f"Unsupported research rule value for {key}")


def submit(db, rule, setup, rationale, supported, priority=1):
    validate_rule(rule)
    if wire(setup) not in supported or not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("Proposal needs one supported exact setup and an explicit hypothesis")
    identity = hashlib.sha256(wire([rule, setup]).encode()).hexdigest()
    with db:
        db.execute(
            "INSERT OR IGNORE INTO proposals(identity,rule,setup,rationale,priority) VALUES(?,?,?,?,?)",
            (identity, wire(rule), wire(setup), rationale, priority),
        )


def initial(db, supported, *, agreements=False):
    # Give each family and player count an early turn. Expanded draws and maps get distinct trials.
    labels = {
        "card-cash-reserve": "Keep cash for stabilization and the next purchase before paying for another card.",
        "cash-card-surplus": "Spend surplus cash on an optional card when stabilization remains affordable.",
        "commodity-pay-now": "Take a favorable private-hand commodity payout before another market changes hands.",
        "peaceful-market": "Prefer a guaranteed completed market to a low-probability attack using at least as many tokens.",
    }
    labels[AGREEMENT_RULE] = "Require a minimum return from a commodity agreement."
    strengths = dict(DEFAULT_RULES)
    if agreements:
        strengths[AGREEMENT_RULE] = (5, 15)
    families = list(strengths)
    for strength in (0, 1):
        for map_id, draw in (
            ("standard", False),
            ("european", True),
            ("european", False),
            ("standard", True),
        ):
            for rotation in range(len(families)):
                for i, count in enumerate((4, 3, 5, 6)):
                    f = families[(rotation + i) % len(families)]
                    setup = dict(
                        count=count,
                        map=map_id,
                        drawThree=draw,
                        deckModification=False,
                        initialCard="any",
                        immediateMasterArtDiscard=False,
                        rebuiltMarkerBonus="exclude",
                    )
                    if wire(setup) in supported:
                        submit(
                            db,
                            dict(family=f, threshold=strengths[f][strength]),
                            setup,
                            labels[f],
                            supported,
                            priority=0,
                        )


def choose_trial(db, release, fingerprint, policies, pilot=None, *, expansion_cards=False, priorities=()):
    rows = db.execute(
        """SELECT t.*,p.rule,p.setup FROM trials t JOIN proposals p ON p.id=t.proposal
        WHERE release=? AND closed IS NULL ORDER BY t.stage='replication' DESC, t.id""",
        (release,),
    )
    opened = rows.fetchall()
    order = {proposal: index for index, proposal in enumerate(priorities)}
    agreement_trials = db.execute(
        """SELECT count(*) FROM trials t JOIN proposals p ON p.id=t.proposal
           WHERE t.release=? AND t.stage='discovery' AND json_extract(p.rule,'$.family')=?""",
        (release, AGREEMENT_RULE),
    ).fetchone()[0]

    def rank(row, proposal_id):
        first_group = agreement_trials < 4 or (agreement_trials == 4 and "proposal" in row.keys())
        if (first_group and json.loads(row["rule"])["family"] == AGREEMENT_RULE
                and policies.get(row["setup"], {}).get("agreements")):
            return (0, 0)
        return (1, order[proposal_id]) if proposal_id in order else (2, 0)

    if opened and opened[0]["stage"] == "replication":
        return opened[0]
    existing = min(opened, key=lambda row: rank(row, row["proposal"]), default=None)
    for stage in ("replication", "discovery"):
        query = """SELECT p.* FROM proposals p WHERE NOT EXISTS(SELECT 1 FROM trials t WHERE
            t.proposal=p.id AND t.release=? AND t.stage=?)"""
        params = [release, stage]
        if stage == "replication":
            query += """ AND EXISTS(SELECT 1 FROM trials t WHERE t.proposal=p.id AND t.release=?
                AND t.stage='discovery' AND t.verdict='advance')"""
            params.append(release)
        if stage == "discovery":
            # 1. Untested mechanism and exact setup, 2. untouched strength, 3. documented retest.
            # Trials on previous releases count toward novelty. Replications and open banks stay pinned.
            query += " AND (? OR json_extract(p.rule, '$.family') != ?)"
            params.extend((expansion_cards, EXPANSION_CARD_RULE))
            query += """ AND (
                 NOT EXISTS(SELECT 1 FROM trials past WHERE past.proposal=p.id)
                 OR EXISTS(SELECT 1 FROM retests r WHERE r.proposal=p.id AND r.release=? AND r.runtime=?))
                 ORDER BY
                   EXISTS(SELECT 1 FROM trials past WHERE past.proposal=p.id),
                   EXISTS(SELECT 1 FROM trials past JOIN proposals old ON old.id=past.proposal
                       WHERE old.setup=p.setup AND json_extract(old.rule,'$.family')=json_extract(p.rule,'$.family')),
                   p.priority DESC,p.id"""
            params.extend((release, fingerprint))
        else:
            query += " ORDER BY p.priority DESC,p.id"
        eligible = [p for p in db.execute(query, params) if p["setup"] in policies and (
            json.loads(p["rule"])["family"] != AGREEMENT_RULE or policies[p["setup"]].get("agreements")
        ) and (
            bool(policies[p["setup"]].get("contextualReview", False))
            or set(json.loads(p["rule"])) == {"family", "threshold"}
        )]
        if stage == "discovery" and pilot:
            eligible = model_review.order_pilot(db, eligible, pilot)
        if stage == "discovery":
            eligible.sort(key=lambda proposal: rank(proposal, proposal["id"]))
            if existing is not None and (
                not eligible or rank(existing, existing["proposal"]) <= rank(eligible[0], eligible[0]["id"])
            ):
                return existing
        proposal = next(iter(eligible), None)
        if proposal:
            version = policies[proposal["setup"]]["version"]
            spec = wire(PROTOCOL)
            if stage == "replication":
                prior = db.execute(
                    """SELECT t.runtime,t.version,s.specification FROM trials t
                       JOIN protocols s ON s.trial=t.id
                       WHERE t.proposal=? AND t.release=? AND t.stage='discovery'""",
                    (proposal["id"], release),
                ).fetchone()
                fingerprint, version, spec = tuple(prior)
            # The first installed v1 discovery bank predated the explicit replication-size field.
            # Its registered replication target was 1,680, including when resumed after an upgrade.
            goal = json.loads(spec).get(stage + "_pairs", 1680 if stage == "replication" else 240)
            with db:
                saved = db.execute(
                    """INSERT INTO trials(proposal,release,runtime,version,stage,goal,created)
                       VALUES(?,?,?,?,?,?,?)""",
                    (proposal["id"], release, fingerprint, version, stage, goal, time.time()),
                )
                db.execute("INSERT INTO protocols VALUES(?,?)", (saved.lastrowid, spec))
            return db.execute(
                """SELECT t.*,p.rule,p.setup FROM trials t JOIN proposals p ON p.id=t.proposal WHERE t.id=?""",
                (saved.lastrowid,),
            ).fetchone()
    return None


def close_trial(db, t):
    column = db.execute("SELECT receipt FROM pairs WHERE trial=? ORDER BY idx", (t["id"],))
    receipts = [json.loads(row[0]) for row in column]
    if len(receipts) != t["goal"]:
        raise ValueError("Full fixed paired bank is required before examining outcomes")
    n = len(receipts)
    protocol = json.loads(
        db.execute("SELECT specification FROM protocols WHERE trial=?", (t["id"],)).fetchone()[0]
    )
    if protocol["method"] != "seat-stratified-paired-v1":
        raise ValueError("Use the bank's registered estimator")
    cells = {}
    for row in receipts:
        cells.setdefault(row["game"]["seat"], []).append(row["candidate"] - row["control"])
    if len(cells) != json.loads(t["setup"])["count"] or min(map(len, cells.values())) < 2:
        raise ValueError("Incomplete seat rotation in the fixed bank")
    estimate = mean(mean(s) for s in cells.values())
    se = math.sqrt(sum(variance(s) / len(s) for s in cells.values())) / len(cells)
    changed = sum(row["first"] is not None for row in receipts)
    stats = {
        "pairs": n,
        "actual_interventions": changed,
        "control": mean(r["control"] for r in receipts),
        "candidate": mean(r["candidate"] for r in receipts),
        "gain_pp": 100 * estimate,
        "ci95_pp": [100 * (estimate - 1.96 * se), 100 * (estimate + 1.96 * se)],
    }
    if t["stage"] == "discovery":
        verdict = (
            "advance"
            if changed >= protocol["discovery_changes"] and estimate >= protocol["gain"]
            else "retire"
        )
    else:
        verdict = (
            "qualification-lead"
            if changed >= protocol["replication_changes"]
            and estimate >= protocol["gain"]
            and estimate - NormalDist().inv_cdf(protocol["replication_confidence"]) * se > 0
            else "not-replicated"
        )
    with db:
        db.execute(
            "UPDATE trials SET closed=?,verdict=?,stats=? WHERE id=? AND closed IS NULL",
            (time.time(), verdict, wire(stats), t["id"]),
        )


def record_event(db, state, detail):
    last = db.execute("SELECT state,detail FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
    if not last or tuple(last) != (state, detail):
        with db:
            db.execute("INSERT INTO events VALUES(?,?,?)", (time.time(), state, detail))


def import_queue(home, db, supported):
    inbox = home / "inbox"
    inbox.mkdir(exist_ok=True)
    for path in sorted(inbox.glob("*.json"))[:50]:
        try:
            data = json.loads(path.read_text())
            priority = model_review.inbox_priority(home, path, data)
            submit(db, data["rule"], data["setup"], data["rationale"], supported, priority)
        except (KeyError, TypeError, ValueError) as exc:
            path.with_suffix(".error").write_text(str(exc) + "\n")
            path.replace(path.with_suffix(".rejected"))
        else:
            path.replace(path.with_suffix(".accepted"))


def request_retest(db, home, release, fingerprint, policies, trial_id, reason, evidence):
    """Authorize one previously attempted hypothesis on a changed release with an auditable reason."""
    if not reason.strip() or not evidence.strip():
        raise ValueError(
            "A causal reason and a specific supporting evidence reference are required"
        )
    prior = db.execute(
        """SELECT t.*,p.setup FROM trials t JOIN proposals p ON p.id=t.proposal
                          WHERE t.id=?""",
        (trial_id,),
    ).fetchone()
    if not prior or prior["release"] == release or prior["setup"] not in policies:
        raise ValueError(
            "Select a previously attempted trial on a different release and supported setup"
        )
    current = runtime.incumbent_inputs(home, release, fingerprint, prior["setup"])
    history = db.execute(
        "SELECT DISTINCT release,runtime FROM trials WHERE proposal=?", (prior["proposal"],)
    )
    for old_release, old_pack in history:
        if old_release == release:
            raise ValueError("This proposal already has a bank on the current release")
        if runtime.incumbent_inputs(home, old_release, old_pack, prior["setup"]) == current:
            raise ValueError(
                "This proposal has already been attempted on these exact registered executable and policy inputs"
            )
    with db:
        db.execute(
            """INSERT OR IGNORE INTO retests VALUES(?,?,?,?,?,?,?,?)""",
            (
                prior["proposal"],
                release,
                fingerprint,
                trial_id,
                time.time(),
                reason,
                evidence,
                current,
            ),
        )


def reserve_seed(db, trial_id, index):
    """Reserve a unique paired world before dispatch. Retries reuse the same world."""
    existing = db.execute(
        "SELECT seed FROM intentions WHERE trial=? AND idx=?", (trial_id, index)
    ).fetchone()
    if existing is not None:
        return existing[0]
    # The upper sixteenth of the 48-bit range is reserved for the ongoing campaign.
    with db:
        while True:
            seed = (15 << 44) + secrets.randbelow(1 << 44)
            result = db.execute(
                "INSERT INTO intentions VALUES(?,?,?) ON CONFLICT(seed) DO NOTHING",
                (trial_id, index, seed),
            )
            if result.rowcount == 1:
                return seed


def pending_replication(db, release):
    return db.execute(
        """SELECT t.*,p.rule,p.setup FROM trials t JOIN proposals p ON p.id=t.proposal
           WHERE t.stage='replication' AND t.closed IS NULL
           ORDER BY t.release=? DESC, t.id LIMIT 1""", (release,),
    ).fetchone()


def receipt_matches(receipt, request, bound):
    same_trace = receipt["controlDigest"] == receipt["candidateDigest"]
    if bound.get("agreements"):
        same_trace &= receipt["controlDiscussionDigest"] == receipt["candidateDiscussionDigest"]
    first = receipt["first"]
    return (
        all(receipt[k] == value for k, value in request.items())
        and receipt["asset"] == bound["asset"]
        and all(0 <= receipt[key] <= 1 for key in ("control", "candidate"))
        and (first is None) == same_trace
        and (first is None or first["ordinary"] != first["candidate"])
    )


def run_trial(db, trial, pack, manifest, budget, lanes, home, remote_lanes):
    setup = json.loads(trial["setup"])
    rule = json.loads(trial["rule"])
    bound = json.loads((pack / "setups.json").read_text())[trial["setup"]]
    done = {row[0] for row in db.execute("SELECT idx FROM pairs WHERE trial=?", (trial["id"],))}
    todo = [index for index in range(trial["goal"]) if index not in done][:budget]
    jobs = [(index, {
        "game": dict(setup, seat=index % setup["count"], seed=reserve_seed(db, trial["id"], index)),
        "rule": rule, "version": trial["version"], "market": bound["market"],
    }) for index in todo]
    command = [
        manifest["java"], "-Xms32m", "-Xmx384m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
        "-cp", str(pack / "classes") + os.pathsep + str(pack / "lib/*"),
        "ResearchPair", str(pack / "assets"),
    ]
    if jobs:
        config = {"remote_workers": 0}
        proof_file = home / "remote-runtimes" / pack.name / "parity.json"
        if remote_lanes and proof_file.is_file():
            proof = json.loads(proof_file.read_text())
            if proof["runtime"] != pack.name:
                raise ValueError("Remote proof is bound to a different paired runtime.")
            config = {"remote_workers": min(remote_lanes, max(0, len(jobs) - lanes)),
                      "host": proof["host"], "worker": proof["worker"]}

        def write(index, request, receipt):
            with db:
                db.execute("INSERT INTO pairs VALUES(?,?,?,?,?)", (
                    trial["id"], index, request["game"]["seed"], time.time(), wire(receipt),
                ))
            done.add(index)

        with (home / "compute.jsonl").open("ab") as log:
            log.write((wire({"event": "batch", "trial": trial["id"], "local": min(lanes, len(jobs)),
                             "remote": config["remote_workers"], "requested": len(jobs)}) + "\n").encode())
            log.flush()
            paired_compute.run_pairs(
                command, jobs, lanes, config, log,
                lambda receipt, request: receipt_matches(receipt, request, bound), write,
            )
    if len(done) == trial["goal"]:
        close_trial(db, trial)


def worker_schedule(home):
    path = home / "schedule.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def work(args):
    with (args.home / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with closing(connect(args.home)) as db:
            repo = Path((args.home / "repository").read_text().strip())
            schedule = worker_schedule(args.home)
            lanes = schedule.get("localLanes", 1)
            remote_lanes = schedule.get("remoteLanes", 0)
            qualifying = db.execute(
                """SELECT 1 FROM trials t WHERE t.verdict='qualification-lead' AND
                   (SELECT status FROM dispositions WHERE trial=t.id ORDER BY time DESC LIMIT 1)
                       = 'qualifying' LIMIT 1"""
            ).fetchone()
            if qualifying:
                remote_lanes = 0
            if type(remote_lanes) is not int or not 0 <= remote_lanes <= 10:
                raise ValueError("Remote lanes must fit the ten shared Callisto slots.")
            if type(lanes) is not int or not 1 <= lanes <= min(os.cpu_count() or 1, 10):
                raise ValueError("Local lanes must fit the host's logical CPU count and the ten-lane limit.")
            try:
                release = runtime.current_release(repo)
            except (subprocess.SubprocessError, ValueError) as exc:
                release = ""
                record_event(db, "release-lookup-failed", type(exc).__name__)
            trial = pending_replication(db, release)
            if trial is None and release:
                path = args.home / "runtimes" / release / "active"
                if not path.is_file():
                    record_event(db, "awaiting-current-runtime", release)
                    return
                active_pack, active_manifest = runtime.manifest(args.home, release)
                policies = json.loads((active_pack / "setups.json").read_text())
                initial(db, set(policies), agreements=any(site.get("agreements") for site in policies.values()))
                import_queue(args.home, db, set(policies))
                if "classes/ReviewReplay.class" in active_manifest["files"]:
                    for site in policies.values():
                        site["contextualReview"] = True
                trial = choose_trial(
                    db, release, active_pack.name, policies, model_review.active_pilot(args.home),
                    expansion_cards="classes/ResearchPair$ExpansionCardBeforeAttack.class" in active_manifest["files"],
                    priorities=schedule.get("priorityProposals", ()),
                )
                if trial is None:
                    record_event(db, "awaiting-new-hypothesis", release)
                    return
            if trial is None:
                return
            record_event(db, "running", trial["release"])
            try:
                pack, manifest = runtime.manifest(args.home, trial["release"], trial["runtime"])
                run_trial(db, trial, pack, manifest, args.pairs, lanes, args.home, remote_lanes)
                return True
            except (KeyError, OSError, RuntimeError, ValueError) as exc:
                record_event(db, "paired-worker-fault", f"{trial['release'][:8]} trial {trial['id']}: {exc}")
                raise


def trial_strategy(trial):
    rule = json.loads(trial["rule"])
    threshold = rule["threshold"]
    descriptions = {
        "cash-card-surplus": f"buying an extra card with at least ${threshold} left after stabilization",
        "card-cash-reserve": f"keeping ${threshold} in reserve after stabilization before buying a card",
        "commodity-pay-now": f"playing a commodity card when it pays at least ${threshold} more than any rival earns",
        AGREEMENT_RULE: f"requiring at least ${threshold} in the offered commodity return band",
        EXPANSION_CARD_RULE: f"buying the first expansion card before an attack below {threshold}% in epochs one or two",
        "peaceful-market": f"taking a guaranteed market when an attack has less than a {threshold}% chance of success",
    }
    family = rule["family"]
    return descriptions[family] if family in descriptions else f"{family.replace('-', ' ')} at {threshold}"


def trial_setup(trial):
    setup = json.loads(trial["setup"])
    variants = [
        label
        for enabled, label in (
            (setup["map"] != "standard", f"the {setup['map']} map"),
            (setup["drawThree"], "draw three"),
            (setup["deckModification"], "the modified deck"),
            (setup["initialCard"] != "any", f"the {setup['initialCard']} starting-card option"),
            (setup["immediateMasterArtDiscard"], "immediate Master Art discard"),
            (setup["rebuiltMarkerBonus"] != "exclude", "the rebuilt marker bonus"),
        )
        if enabled
    ]
    count_labels = {3: "three", 4: "four", 5: "five", 6: "six"}
    description = f"{count_labels[setup['count']]}-player games"
    return description + " with " + ", ".join(variants) if variants else description


def first_place_change(gain):
    if gain >= 0.005:
        return f"raised the first-place share by {gain:.2f} percentage points"
    if gain <= -0.005:
        return f"lowered the first-place share by {-gain:.2f} percentage points"
    return "left the first-place share unchanged"


def prose_report(rows, leads, active, latest):
    paragraphs = []
    retired = defaultdict(list)
    discoveries = {(t["proposal"], t["release"]): t for t in rows if t["stage"] == "discovery"}
    replicated = {(t["proposal"], t["release"]) for t in rows if t["stage"] == "replication"}
    for t in rows:
        identity = (t["proposal"], t["release"])
        if t["stage"] == "discovery" and identity in replicated:
            continue
        s = json.loads(t["stats"])
        change = first_place_change(s["gain_pp"])
        subject = f"In {trial_setup(t)}, {trial_strategy(t)}"
        if t["verdict"] == "advance":
            paragraphs.append(
                f"{subject} {change} against released Hard over {s['pairs']:,} paired deals. "
                "That earned an independent retest."
            )
        elif t["stage"] == "replication":
            comparison = f"{subject} {change} against released Hard on {s['pairs']:,} fresh paired deals."
            if identity in discoveries:
                initial = json.loads(discoveries[identity]["stats"])
                initial_change = first_place_change(initial["gain_pp"])
                comparison = (
                    f"{subject} {initial_change} against released Hard on {initial['pairs']:,} paired deals. "
                    f"On {s['pairs']:,} fresh paired deals, the same rule {change}."
                )
            if t["verdict"] == "qualification-lead":
                comparison += " The rule earned formal qualification testing."
            elif s["gain_pp"] > 0:
                comparison += " The retest fell short of the bar for formal qualification."
            paragraphs.append(comparison)
        else:
            result = "never changed Hard’s choices" if s["actual_interventions"] == 0 else change
            retired[trial_setup(t)].append(f"{trial_strategy(t)} {result}")

    if retired:
        paragraphs.append(
            " ".join(f"In {setup}, " + ", and ".join(results) + "." for setup, results in retired.items())
            + " The initial results did not warrant a retest."
        )
    if not paragraphs:
        paragraphs.append("No paired comparison had finished by this checkpoint.")
    if leads:
        count = len(leads)
        paragraphs.append(f"The qualification and release queue includes {count} "
                          f"independently replicated {'strategy' if count == 1 else 'strategies'}.")
    if active:
        stage = "An independent retest" if active["stage"] == "replication" else "An initial comparison"
        paragraphs.append(
            f"{stage} of {trial_strategy(active)} in {trial_setup(active)} had completed "
            f"{active['pairs']:,} of {active['goal']:,} paired deals at the reporting cutoff."
        )
    if latest and latest["state"] != "running":
        statuses = {
            "release-lookup-failed": "The worker could not verify which version of Hard is live.",
            "awaiting-current-runtime": "The worker is waiting for a test runtime for the live release.",
            "awaiting-new-hypothesis": "The worker is waiting for a new strategy to test.",
            "paired-worker-fault": "The paired worker hit an error during the latest run.",
        }
        state = latest["state"]
        paragraphs.append(statuses[state] if state in statuses else "The research worker reported a status change.")
    return "\n\n".join(paragraphs)


def report(home, cutoff=None, *, prose=False):
    end = time.time() if cutoff is None else cutoff
    if not db_path(home).is_file():
        return "The paired worker has not started."
    with closing(sqlite3.connect(db_path(home).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """SELECT t.*,p.rule,p.setup FROM trials t JOIN proposals p ON p.id=t.proposal
            WHERE t.closed <= ? ORDER BY t.closed DESC LIMIT 8""",
            (end,),
        ).fetchall()
        leads = db.execute(
            """SELECT t.release,t.version,p.rule,p.setup,t.stats FROM trials t JOIN proposals p ON p.id=t.proposal
            WHERE t.verdict='qualification-lead' AND t.closed<=? AND COALESCE(
                (SELECT d.status FROM dispositions d WHERE d.trial=t.id AND d.time<=? ORDER BY d.time DESC LIMIT 1),
                'awaiting-qualification') IN ('awaiting-qualification','qualifying','qualified') ORDER BY t.closed DESC""",
            (end, end),
        ).fetchall()
        latest = db.execute(
            "SELECT * FROM events WHERE time<=? ORDER BY rowid DESC LIMIT 1", (end,)
        ).fetchone()
        active = db.execute(
            """SELECT t.id,t.stage,t.release,t.goal,p.rule,p.setup,COUNT(b.idx) AS pairs FROM trials t
            JOIN proposals p ON p.id=t.proposal
            LEFT JOIN pairs b ON b.trial=t.id AND b.completed<=? WHERE t.created<=?
            AND (t.closed IS NULL OR t.closed>?) GROUP BY t.id ORDER BY t.id DESC LIMIT 1""",
            (end, end, end),
        ).fetchone()
        if active and latest and latest["detail"] != active["release"]:
            active = None
        if prose:
            lines = prose_report(rows, leads, active, latest)
            pilot = model_review.summary(home, end)
            return lines + ("\n\n" + pilot if pilot else "")
        lines = []
        for t in rows:
            s = json.loads(t["stats"])
            setup = json.loads(t["setup"])
            rule = json.loads(t["rule"])
            options = ", ".join(f"{k}={v}" for k, v in setup.items() if k != "count")
            lines.append(
                f"{setup['count']} players, {options}. {rule['family']} at {rule['threshold']} "
                f"(trial {t['id']}) against released {t['version']} ({t['release'][:8]}), {t['stage']}: "
                f"{s['gain_pp']:+.2f} percentage points on {s['pairs']} paired deals "
                f"({s['actual_interventions']} with a changed command), {t['verdict']}."
            )
        if leads:
            lines.append(
                f"Qualification queue: {len(leads)} independently replicated exact-setup leads in progress or awaiting qualification or release. See the leads command for each study or disposition."
            )
        if active:
            lines.append(
                f"Latest open {active['stage']} bank against {active['release'][:8]}: {active['pairs']}/{active['goal']} paired deals."
            )
        if latest and latest["state"] != "running":
            lines.append(f"Worker status: {latest['state']} ({latest['detail']}).")
        pilot = model_review.summary(home, end)
        return "\n".join([*lines, *([pilot] if pilot else [])]) or "No paired bank had closed by this checkpoint."


def record_qualification(db, trial, status, evidence):
    """Keep one resumable qualification per replicated lead across scheduled checkpoints."""
    if not evidence.strip():
        raise ValueError("A durable study, qualification report or release reference is required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        lead = db.execute(
            "SELECT id FROM trials WHERE id=? AND verdict='qualification-lead'", (trial,)
        ).fetchone()
        if not lead:
            raise ValueError("Use an independently replicated lead ID")
        latest = db.execute(
            "SELECT status,evidence FROM dispositions WHERE trial=? ORDER BY time DESC LIMIT 1",
            (trial,),
        ).fetchone()
        if latest and tuple(latest) == (status, evidence):
            return
        if status == "qualifying" and latest:
            raise ValueError(f"Qualification already recorded. Resume or review {latest[1]}")
        db.execute(
            "INSERT INTO dispositions VALUES(?,?,?,?)", (trial, status, evidence, time.time())
        )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    install = sub.add_parser("register")
    for name in ("repo", "server-lib", "assets", "jdk", "parity", "attestation"):
        install.add_argument("--" + name, type=Path, required=True)
    install.add_argument("--release", required=True)
    worker = sub.add_parser("work")
    worker.add_argument("--pairs", type=int, default=16)
    query = sub.add_parser("report")
    query.add_argument("--before", type=float)
    query.add_argument("--prose", action="store_true")
    sub.add_parser("leads")
    note = sub.add_parser("record-qualification")
    note.add_argument("--trial", required=True, type=int)
    note.add_argument(
        "--status", required=True, choices=["qualifying", "not-qualified", "qualified", "released"]
    )
    note.add_argument(
        "--evidence", required=True, help="Durable qualification report, PR or deployment reference"
    )
    retest = sub.add_parser("request-retest")
    retest.add_argument("--trial", required=True, type=int)
    retest.add_argument("--reason", required=True)
    retest.add_argument("--evidence", required=True)
    add = sub.add_parser("enqueue")
    add.add_argument("file", type=Path)
    args = parser.parse_args()
    args.home = args.home.resolve()
    args.home.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.action == "register":
        release = runtime.install(
            args.home,
            args.repo,
            args.release,
            args.server_lib,
            args.assets,
            args.jdk,
            args.parity,
            args.attestation,
        )
        (args.home / "repository").write_text(str(args.repo.resolve()) + "\n")
        print(f"Registered immutable {release} offline runtime at {args.home}")
    elif args.action == "report":
        print(report(args.home, args.before, prose=args.prose))
    elif args.action == "record-qualification":
        with closing(connect(args.home)) as db:
            record_qualification(db, args.trial, args.status, args.evidence)
    elif args.action == "leads":
        with closing(
            sqlite3.connect(db_path(args.home).resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.row_factory = sqlite3.Row
            for r in db.execute(
                """SELECT t.id,t.release,t.runtime,t.version,p.rule,p.setup,p.rationale,t.stats,
                (SELECT d.status FROM dispositions d WHERE d.trial=t.id ORDER BY d.time DESC LIMIT 1) AS formalStatus,
                (SELECT d.evidence FROM dispositions d WHERE d.trial=t.id ORDER BY d.time DESC LIMIT 1) AS formalEvidence
                FROM trials t JOIN proposals p ON p.id=t.proposal WHERE t.verdict='qualification-lead'
                ORDER BY t.closed DESC"""
            ):
                out = dict(r)
                for key in ("rule", "setup", "stats"):
                    out[key] = json.loads(out[key])
                print(wire(out))
    elif args.action in ("enqueue", "request-retest"):
        repo = Path((args.home / "repository").read_text().strip())
        release = runtime.current_release(repo)
        pack, _ = runtime.manifest(args.home, release)
        policies = json.loads((pack / "setups.json").read_text())
        with closing(connect(args.home)) as db:
            if args.action == "request-retest":
                request_retest(
                    db,
                    args.home,
                    release,
                    pack.name,
                    policies,
                    args.trial,
                    args.reason,
                    args.evidence,
                )
            else:
                payload = json.loads(args.file.read_text())
                submit(db, payload["rule"], payload["setup"], payload["rationale"], set(policies))
    else:
        if not 1 <= args.pairs <= 128:
            raise ValueError("Each worker tick accepts 1 to 128 paired deals")
        while work(args) and worker_schedule(args.home).get("continuous") is True:
            pass


if __name__ == "__main__":
    main()
