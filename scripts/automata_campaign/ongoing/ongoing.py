"""Persistent paired discovery and independent replication for AoR Hard."""

import argparse
from datetime import datetime, timezone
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
DISCOVERY_QUEUE_TARGET = 6
PARALLEL_QUEUE_TARGET = 24
RESERVE_SIZE = 8
DEFAULT_RULES = {
    "card-cash-reserve": (25, 45),
    "cash-card-surplus": (30, 55),
    "commodity-pay-now": (15, 30),
    "peaceful-market": (55, 75),
}
EXPANSION_CARD_RULE = "expansion-card-before-attack"
AGREEMENT_RULE = "payout-return-floor"
INITIATIVE_RULES = {"after-tied-rival", "bid-past-rival"}
SUPPORTED_RULES = set(DEFAULT_RULES) | INITIATIVE_RULES | {EXPANSION_CARD_RULE, AGREEMENT_RULE}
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
CREATE TABLE IF NOT EXISTS proposal_screens(
 proposal INTEGER NOT NULL REFERENCES proposals, release TEXT NOT NULL, runtime TEXT NOT NULL,
 completed REAL NOT NULL, changed INTEGER NOT NULL, replays TEXT NOT NULL,
 PRIMARY KEY(proposal,release,runtime));
CREATE TABLE IF NOT EXISTS protocols(trial INTEGER PRIMARY KEY REFERENCES trials, specification TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intentions(trial INTEGER NOT NULL REFERENCES trials, idx INTEGER NOT NULL, seed INTEGER UNIQUE NOT NULL, PRIMARY KEY(trial,idx));
CREATE TABLE IF NOT EXISTS pairs (
 trial INTEGER NOT NULL REFERENCES trials, idx INTEGER NOT NULL, seed INTEGER UNIQUE NOT NULL,
 completed REAL NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(trial,idx));
CREATE TABLE IF NOT EXISTS dispositions(trial INTEGER NOT NULL REFERENCES trials, status TEXT NOT NULL, evidence TEXT NOT NULL, time REAL NOT NULL, PRIMARY KEY(trial,time));
CREATE TABLE IF NOT EXISTS qualification_notes(
 trial INTEGER NOT NULL, time REAL NOT NULL, outcome TEXT NOT NULL, next_step TEXT NOT NULL,
 PRIMARY KEY(trial,time), FOREIGN KEY(trial,time) REFERENCES dispositions(trial,time));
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
    if family == "after-tied-rival":
        limits["threshold"] = (1, 1)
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
            """INSERT INTO proposals(identity,rule,setup,rationale,priority) VALUES(?,?,?,?,?)
               ON CONFLICT(identity) DO UPDATE SET rationale=excluded.rationale,priority=excluded.priority
               WHERE proposals.priority<0 AND excluded.priority>0 AND NOT EXISTS(
                   SELECT 1 FROM trials t WHERE t.proposal=proposals.id) AND NOT EXISTS(
                   SELECT 1 FROM proposal_screens s WHERE s.proposal=proposals.id)""",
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


def eligible_proposals(db, release, fingerprint, policies, stage, pilot=None, *, expansion_cards=False,
                       initiative=False):
    """Return unstarted proposals admitted for this release and stage."""
    query = """SELECT p.*,s.changed AS screen_changes FROM proposals p
        LEFT JOIN proposal_screens s ON s.proposal=p.id AND s.release=? AND s.runtime=?
        WHERE NOT EXISTS(SELECT 1 FROM trials t WHERE t.proposal=p.id AND t.release=? AND t.stage=?)"""
    params = [release, fingerprint, release, stage]
    if stage == "replication":
        query += """ AND EXISTS(SELECT 1 FROM trials t WHERE t.proposal=p.id AND t.release=?
            AND t.stage='discovery' AND t.verdict='advance')"""
        params.append(release)
    if stage == "discovery":
        query += " AND (s.changed IS NULL OR s.changed>0)"
        # 1. Untested mechanism and exact setup, 2. untouched strength, 3. documented retest.
        # Trials on previous releases count toward novelty. Replications and open banks stay pinned.
        query += " AND (? OR json_extract(p.rule, '$.family') != ?)"
        params.extend((expansion_cards, EXPANSION_CARD_RULE))
        query += """ AND (
             NOT EXISTS(SELECT 1 FROM trials past WHERE past.proposal=p.id)
             OR EXISTS(SELECT 1 FROM retests r WHERE r.proposal=p.id AND r.release=? AND r.runtime=?))
             ORDER BY
               p.priority < 0,
               EXISTS(SELECT 1 FROM trials past WHERE past.proposal=p.id),
               EXISTS(SELECT 1 FROM trials past JOIN proposals old ON old.id=past.proposal
                   WHERE old.setup=p.setup AND json_extract(old.rule,'$.family')=json_extract(p.rule,'$.family')),
               p.priority DESC,p.id"""
        params.extend((release, fingerprint))
    else:
        query += " ORDER BY p.priority DESC,p.id"
    eligible = [p for p in db.execute(query, params) if p["setup"] in policies and (
        stage == "replication" or initiative or json.loads(p["rule"])["family"] not in INITIATIVE_RULES
    ) and (
        json.loads(p["rule"])["family"] != AGREEMENT_RULE or policies[p["setup"]].get("agreements")
    ) and (
        bool(policies[p["setup"]].get("contextualReview", False))
        or set(json.loads(p["rule"])) == {"family", "threshold"}
    )]
    if stage == "discovery" and pilot:
        eligible = model_review.order_pilot(db, eligible, pilot)
    return eligible


def choose_trial(db, release, fingerprint, policies, pilot=None, *, expansion_cards=False, priorities=(),
                 initiative=False, screen=None, prefer_screened=False):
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
        eligible = eligible_proposals(db, release, fingerprint, policies, stage, pilot,
                                      expansion_cards=expansion_cards, initiative=initiative)
        if stage == "discovery":
            eligible.sort(key=lambda proposal: (rank(proposal, proposal["id"]),
                                                prefer_screened and proposal["screen_changes"] is None))
            if existing is not None and (
                not eligible or rank(existing, existing["proposal"]) <= rank(eligible[0], eligible[0]["id"])
            ):
                return existing
        proposal = next(iter(eligible), None)
        if proposal:
            if stage == "discovery" and screen and not screen(proposal):
                return None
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
    # The investigator and simulation worker can both receive proposals between batches.
    with (inbox / ".import.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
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


def pair_command(pack, manifest):
    return [
        manifest["java"], "-Xms32m", "-Xmx384m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
        "-cp", str(pack / "classes") + os.pathsep + str(pack / "lib/*"),
        "ResearchPair", str(pack / "assets"),
    ]


def screen_proposal(db, proposal, pack, manifest, bound):
    """Look only for a changed command. Discovery and replication still get untouched seeds."""
    key = (proposal["id"], manifest["release"], pack.name)
    previous = db.execute(
        "SELECT changed FROM proposal_screens WHERE proposal=? AND release=? AND runtime=?", key,
    ).fetchone()
    if previous:
        return bool(previous[0])
    setup = json.loads(proposal["setup"])
    rule = json.loads(proposal["rule"])
    count = setup["count"]
    # Replay closed controls on this setup. Favor fixtures that exercised the same rule family.
    # One small, seat-balanced bank also covers setups without any archived games.
    source = db.execute(
        """SELECT t.id,t.runtime FROM trials t JOIN proposals p ON p.id=t.proposal
           WHERE t.closed IS NOT NULL AND p.setup=? AND t.stage='discovery'
           ORDER BY (json_extract(p.rule,'$.family')=?) DESC, (t.runtime=?) DESC, t.id DESC LIMIT 1""",
        (proposal["setup"], rule["family"], pack.name),
    ).fetchone()
    records = []
    for seat in range(count):
        if source:
            fixture = db.execute(
                """SELECT seed,json_extract(receipt,'$.controlDigest') digest FROM pairs
                   WHERE trial=? AND idx % ?=? ORDER BY json_type(receipt,'$.first')='object' DESC,idx LIMIT 1""",
                (source["id"], count, seat),
            ).fetchone()
            if fixture:
                records.append((seat, fixture["seed"], fixture["digest"] if source["runtime"] == pack.name else None))
        records.append((seat, (13 << 44) + count * 100 + seat, None))
    replays = []
    # Finish each batch before retaining evidence. A failed process never becomes a negative screen.
    requests = [dict(game=dict(setup, seed=seed, seat=seat), version=bound["version"],
                     market=bound["market"], rule=rule) for seat, seed, _ in records]
    result = subprocess.run(pair_command(pack, manifest), input="".join(wire(r) + "\n" for r in requests),
                            text=True, capture_output=True, check=True, timeout=45 * len(requests))
    receipts = [json.loads(line) for line in result.stdout.splitlines()]
    if len(receipts) != len(requests):
        raise ValueError("Every prescreen replay needs a verified receipt")
    for req, receipt, (_, seed, digest) in zip(requests, receipts, records):
        if not receipt_matches(receipt, req, bound) or (digest and receipt["controlDigest"] != digest):
            raise ValueError("Prescreen did not reproduce the registered controller and replay")
        replay = dict(seed=seed, seat=req["game"]["seat"], first=receipt["first"])
        if "marketAccess" in receipt:
            replay["marketAccess"] = receipt["marketAccess"]
        replays.append(replay)
    changed = sum(r["first"] is not None for r in replays)
    with db:
        db.execute("INSERT INTO proposal_screens VALUES(?,?,?,?,?,?) "
                   "ON CONFLICT(proposal,release,runtime) DO NOTHING",
                   (*key, time.time(), changed, wire(replays)))
        recorded = db.execute("SELECT changed FROM proposal_screens WHERE proposal=? AND release=? AND runtime=?",
                              key).fetchone()
    return bool(recorded[0])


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
    command = pair_command(pack, manifest)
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


def registered_policies(pack, manifest):
    policies = json.loads((pack / "setups.json").read_text())
    files = manifest["files"]
    if "classes/ReviewReplay.class" in files:
        for site in policies.values():
            site["contextualReview"] = True
    return policies, dict(expansion_cards="classes/ResearchPair$ExpansionCardBeforeAttack.class" in files,
                          initiative="classes/ResearchPair$MarketInitiative.class" in files)


RELATED_OPTIONS = {
    "bid-past-rival": ("count", "map"), "after-tied-rival": ("count", "map"),
    "peaceful-market": ("map", "count"), EXPANSION_CARD_RULE: ("map", "drawThree"),
    "card-cash-reserve": ("drawThree", "initialCard"), "cash-card-surplus": ("drawThree", "initialCard"),
    "commodity-pay-now": ("initialCard", "count"), AGREEMENT_RULE: ("count", "initialCard"),
}
OPTION_REASONS = {
    "count": "The number of rivals changes competition for markets and exposure to payouts.",
    "map": "The routes to contested markets change the opportunity cost of the expansion.",
    "drawThree": "Choosing two opening cards changes the marginal value of another card.",
    "initialCard": "The opening card restriction changes the mix of cash and commodity opportunities.",
}


def refill_reserve(db, home, release, fingerprint, policies, pilot=None, **capabilities):
    """Bridge low supply from authored rules with a positive independent retest on a different setup."""
    with (home / "discovery-reserve.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        # Other dispatchers may have made progress since the caller measured the deficit.
        available = eligible_proposals(db, release, fingerprint, policies, "discovery", pilot, **capabilities)
        if len(available) > RESERVE_SIZE // 2:
            return 0
        budget = RESERVE_SIZE - len(available)
        sources = db.execute("""SELECT t.id,p.rule,p.setup FROM trials t JOIN proposals p ON p.id=t.proposal
            WHERE t.release=? AND t.runtime=? AND t.stage='replication' AND t.closed IS NOT NULL
            AND p.priority>0 AND json_extract(t.stats,'$.gain_pp')>0 AND NOT EXISTS(
                SELECT 1 FROM dispositions d WHERE d.trial=t.id AND d.status='not-qualified')
            ORDER BY t.closed DESC""", (release, fingerprint)).fetchall()
        tried = {(r[0], r[1]) for r in db.execute("SELECT json_extract(rule,'$.family'),setup FROM proposals")}
        setups = [(key, json.loads(key)) for key in sorted(policies)]
        choices = {}
        for source in sources:
            rule, original = json.loads(source["rule"]), json.loads(source["setup"])
            family = rule["family"]
            for key, target in setups:
                if (family, key) in tried or (family == AGREEMENT_RULE and not policies[key].get("agreements")):
                    continue
                changed = [option for option in original if original[option] != target[option]]
                if len(changed) != 1 or changed[0] not in RELATED_OPTIONS[family]:
                    continue
                option = changed[0]
                if option == "count" and abs(target[option] - original[option]) != 1:
                    continue
                reason = (f"Follow up independent retest {source['id']} by changing only {option} "
                          f"from {original[option]} to {target[option]}. {OPTION_REASONS[option]}")
                choices.setdefault(family, []).append((rule, target, reason))
                tried.add((family, key))
        # Round-robin the rule families before taking a second transfer from the same family.
        added = 0
        for index in range(max(map(len, choices.values()), default=0)):
            for candidates in choices.values():
                if index < len(candidates):
                    rule, setup, reason = candidates[index]
                    submit(db, rule, setup, reason, policies, priority=-1)
                    added += 1
                    if added >= budget:
                        return added
        return added


def prepare_queue(home, *, inventory_only=False):
    """Prescreen waiting discoveries on the live runtime without opening or advancing a trial."""
    repo = Path((home / "repository").read_text().strip())
    release = runtime.current_release(repo)
    if not (home / "runtimes" / release / "active").is_file() or (inventory_only and not db_path(home).is_file()):
        return dict(release=release, runtime=None, ready=[], pending=[])
    pack, manifest = runtime.manifest(home, release)
    policies, capabilities = registered_policies(pack, manifest)
    pilot = model_review.active_pilot(home)
    target = PARALLEL_QUEUE_TARGET if worker_schedule(home).get("parallelDiscovery") else DISCOVERY_QUEUE_TARGET
    connection = (sqlite3.connect(db_path(home).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
                  if inventory_only else connect(home))
    with closing(connection) as db:
        db.row_factory = sqlite3.Row

        def inventory():
            eligible = eligible_proposals(db, release, pack.name, policies, "discovery", pilot, **capabilities)
            return ([p["id"] for p in eligible if p["screen_changes"]],
                    [p for p in eligible if p["screen_changes"] is None])

        if not inventory_only:
            import_queue(home, db, set(policies))
            ready, pending = inventory()
            if (target == PARALLEL_QUEUE_TARGET and len(ready) + len(pending) <= RESERVE_SIZE // 2
                    and refill_reserve(db, home, release, pack.name, policies, pilot, **capabilities)):
                ready, pending = inventory()
            needed = target - len(ready)
            for proposal in pending[:2 * DISCOVERY_QUEUE_TARGET]:
                if needed <= 0:
                    break
                if screen_proposal(db, proposal, pack, manifest, policies[proposal["setup"]]):
                    needed -= 1
        # The simulation worker may have claimed a prepared discovery while the replays ran.
        ready, pending = inventory()
        last_discovery = db.execute("SELECT COALESCE(MAX(id),0) FROM trials WHERE release=? AND stage='discovery'",
                                    (release,)).fetchone()[0]
        return dict(release=release, runtime=pack.name, ready=ready, pending=[p["id"] for p in pending],
                    target=target, refillAt=target // 2,
                    lastDiscovery=last_discovery)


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
                policies, capabilities = registered_policies(active_pack, active_manifest)
                initial(db, set(policies), agreements=any(site.get("agreements") for site in policies.values()))
                import_queue(args.home, db, set(policies))
                screened_out = False

                def screen(proposal):
                    nonlocal screened_out
                    screened_out = not screen_proposal(
                        db, proposal, active_pack, active_manifest, policies[proposal["setup"]],
                    )
                    return not screened_out

                trial = choose_trial(
                    db, release, active_pack.name, policies, model_review.active_pilot(args.home),
                    priorities=schedule.get("priorityProposals", ()),
                    screen=screen, prefer_screened=schedule.get("parallelDiscovery", False), **capabilities,
                )
                if screened_out:
                    record_event(db, "screened-no-change", release)
                    return True
                if trial is None:
                    if schedule.get("parallelDiscovery") and refill_reserve(
                            db, args.home, release, active_pack.name, policies,
                            model_review.active_pilot(args.home), **capabilities):
                        return True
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
        "cash-card-surplus": f"buying the extra card when paying for it and stabilization leaves at least ${threshold}",
        "card-cash-reserve": f"keeping ${threshold} in reserve after stabilization before buying a card",
        "commodity-pay-now": f"playing a commodity card when it pays at least ${threshold} more than any rival earns",
        "after-tied-rival": "taking the slot immediately after the leading rival on a tied token bid",
        "bid-past-rival": f"spending up to ${threshold} extra to move after a rival with a reachable market and a repeated public bid",
        AGREEMENT_RULE: f"declining commodity deals whose minimum return is below ${threshold}",
        EXPANSION_CARD_RULE: f"buying the first expansion card before an attack below {threshold}% in epochs one or two",
        "peaceful-market": f"taking a guaranteed market when an attack has less than a {threshold}% chance of success",
    }
    family = rule["family"]
    description = descriptions.get(family, f"{family.replace('-', ' ')} at {threshold}")
    if "epoch" in rule:
        description += f" in epoch {rule['epoch']}"
    if "minIncomeGain" in rule:
        description += f" with an income gain of at least ${rule['minIncomeGain']}"
    return description


def trial_setup(trial):
    setup = json.loads(trial["setup"])
    variants = [
        label
        for enabled, label in (
            (setup["drawThree"], "draw three"),
            (setup["deckModification"], "modified deck"),
            (setup["initialCard"] != "any", f"{setup['initialCard']} starting cards"),
            (setup["immediateMasterArtDiscard"], "immediate Master Art discard"),
            (setup["rebuiltMarkerBonus"] != "exclude", "the rebuilt marker bonus"),
        )
        if enabled
    ]
    count_labels = {3: "three", 4: "four", 5: "five", 6: "six"}
    map_name = " " + setup["map"].title() if setup["map"] != "standard" else ""
    description = f"{count_labels[setup['count']]}-player{map_name} games"
    return description + " (" + ", ".join(variants) + ")" if variants else description


def first_place_change(gain):
    if gain >= 0.005:
        return f"raised the first-place share by {gain:.2f} percentage points"
    if gain <= -0.005:
        return f"lowered the first-place share by {-gain:.2f} percentage points"
    return "left the first-place share unchanged"


def trial_result(trial):
    stats = json.loads(trial["stats"])
    change = first_place_change(stats["gain_pp"])
    if not stats["actual_interventions"]:
        change = "never changed Hard’s choices"
    return (f"The trial tested {trial_strategy(trial)} in {trial_setup(trial)}. "
            f"Across {stats['pairs']:,} paired deals against released Hard, it {change}.")


QUALIFICATION = {
    "awaiting-qualification": ("Passed replication. Formal testing is pending.",
                               "Freeze fresh deals for an independent qualification test."),
    "qualifying": ("Independent qualification is underway.",
                   "Finish the independent test and compare first-place finishes."),
    "qualified": ("Passed independent qualification. Release is pending.",
                  "Complete the remaining release checks for the tested setup."),
    "not-qualified": ("Failed independent qualification.", "Retire this candidate for the tested setup."),
    "released": ("Released for the tested setup.", "Use the verified release for subsequent comparisons."),
}


def prose_report(latest_trial, lead, note, active, latest, end):
    outcome = "No paired trial has finished yet."
    next_step = ""
    if lead:
        status, next_step = QUALIFICATION[lead["status"]]
        outcome = f"{status} In {trial_setup(lead)}, the rule calls for {trial_strategy(lead)}."
        if note:
            outcome += " " + note["outcome"]
            next_step = note["next_step"]
        else:
            stats = json.loads(lead["stats"])
            outcome += (f" In the earlier replication, first-place share rose by "
                        f"{stats['gain_pp']:.2f} percentage points on {stats['pairs']:,} fresh deals.")

    paragraphs = []
    if lead and latest_trial and latest_trial["closed"] < end - 12 * 3600:
        paragraphs.append("No new paired trial finished in the past 12 hours.")
    elif latest_trial and (not lead or lead["id"] != latest_trial["id"]):
        decisions = {
            "advance": "This earned a fresh retest.",
            "not-replicated": "This version fell short on the independent retest and was retired.",
            "retire": "This version was retired.",
            "qualification-lead": "Advance to independent qualification.",
        }
        finding = trial_result(latest_trial) + " " + decisions[latest_trial["verdict"]]
        date = datetime.fromtimestamp(latest_trial["closed"], timezone.utc)
        if lead:
            paragraphs.append(f"Latest trial ({date:%b %d} UTC)\n{finding}")
        else:
            outcome = f"The last trial closed on {date:%b %d} UTC. {finding}"
    research_step = {
        "release-lookup-failed": "Verify the deployed Hard version before starting another comparison.",
        "awaiting-current-runtime": "Register the tested runtime for the current release so comparisons can resume.",
        "awaiting-new-hypothesis": "Discovery is idle until the research team submits a new strategy.",
        "paired-worker-fault": "Resolve the worker error and resume the interrupted comparison.",
    }.get(latest["state"] if latest else None)
    if active and not research_step:
        stage = "independent retest" if active["stage"] == "replication" else "initial comparison"
        research_step = (f"Finish the {stage} of {trial_strategy(active)} in {trial_setup(active)} "
                         f"({active['pairs']:,} of {active['goal']:,} paired deals complete).")
    steps = " ".join(filter(None, (next_step, research_step))) or (
        "Retest the rule on fresh deals." if latest_trial and latest_trial["verdict"] == "advance"
        else "Run the next paired comparison.")
    return "\n\n".join([f"Outcome\n{outcome}", f"Next step\n{steps}", *paragraphs])


def market_access_result(db, trial):
    if not trial or json.loads(trial["rule"])["family"] not in INITIATIVE_RULES:
        return ""
    result = db.execute("""
        SELECT COUNT(*),SUM(json_extract(receipt,'$.marketAccess.control.available')),
               SUM(json_extract(receipt,'$.marketAccess.candidate.available'))
        FROM pairs WHERE trial=? AND json_type(receipt,'$.marketAccess.control.available') IN ('true','false')
        AND json_type(receipt,'$.marketAccess.candidate.available') IN ('true','false')
        AND json_extract(receipt,'$.marketAccess.control.market')=json_extract(receipt,'$.marketAccess.candidate.market')
    """, (trial["id"],)).fetchone()
    count, control, candidate = result
    if not count:
        return ""
    return (f"After the first changed bid, the same target market was available at the focal player's "
            f"first expansion decision in {candidate} of {count} observed deals with the new rule "
            f"and {control} of {count} with released Hard.")


def supply_report(db, end, window=3 * 3600):
    """Measure candidate starvation from timestamped worker transitions, up to the report cutoff."""
    start = end - window
    prior = db.execute("SELECT state FROM events WHERE time<=? ORDER BY time DESC,rowid DESC LIMIT 1",
                       (start,)).fetchone()
    events = db.execute("SELECT time,state FROM events WHERE time>? AND time<=? ORDER BY time,rowid",
                        (start, end))
    if prior is None:
        first = events.fetchone()
        if first is None:
            return ""
        start, state = first
    else:
        state = prior[0]
    cursor = start
    waiting = 0
    for at, following in events:
        if state == "awaiting-new-hypothesis":
            waiting += at - cursor
        cursor, state = at, following
    if state == "awaiting-new-hypothesis":
        waiting += end - cursor
    observed = end - start
    if observed < 60:
        return ""
    discoveries = db.execute("SELECT COUNT(*) FROM trials WHERE stage='discovery' AND created>=? AND created<=?",
                             (start, end)).fetchone()[0]
    summary = (f"Workers started {discoveries} initial comparisons in {observed / 60:.0f} observed minutes "
               f"and spent {waiting / 60:.1f} minutes waiting for candidates ({100 * waiting / observed:.0f}%).")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_screens'").fetchone():
        direct, reserve = db.execute("""SELECT COUNT(CASE WHEN p.priority>0 THEN 1 END),
            COUNT(CASE WHEN p.priority<0 THEN 1 END) FROM proposal_screens s
            JOIN proposals p ON p.id=s.proposal WHERE s.changed>0 AND s.completed>=? AND s.completed<=?""",
                                     (start, end)).fetchone()
        summary += f" Replay screens admitted {direct} investigator or user proposals and {reserve} reserve candidates."
    return summary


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
        # A disposition can arrive long after its trial has dropped out of the recent results.
        leads = db.execute(
            """SELECT t.id,t.stats,p.rule,p.setup,d.time,
                COALESCE(d.status,'awaiting-qualification') AS status
            FROM trials t JOIN proposals p ON p.id=t.proposal
            LEFT JOIN dispositions d ON d.trial=t.id AND d.time=(
                SELECT MAX(time) FROM dispositions WHERE trial=t.id AND time<=?)
            WHERE t.verdict='qualification-lead' AND t.closed<=?
            ORDER BY COALESCE(d.time,t.closed) DESC, t.id DESC""", (end, end),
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
            # Keep open decisions visible. A finished release leads its own reporting window,
            # then newer experiments lead the next reports.
            lead = next((item for item in leads if item["status"] not in {"released", "not-qualified"}
                         or item["time"] >= end - 12 * 3600), None)
            if not lead and leads and (not rows or rows[0]["closed"] <= leads[0]["time"]):
                lead = leads[0]
            note = None
            # Historical read-only ledgers may predate the optional reader-facing notes.
            if lead and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='qualification_notes'"
            ).fetchone():
                note = db.execute(
                    "SELECT outcome,next_step FROM qualification_notes WHERE trial=? AND time=?",
                    (lead["id"], lead["time"]),
                ).fetchone()
            newest = rows[0] if rows else None
            summary = prose_report(newest, lead, note, active, latest, end)
            if newest and newest["closed"] >= end - 12 * 3600:
                access = market_access_result(db, newest)
                if access:
                    summary += "\n\n" + access
            supply = supply_report(db, end)
            if supply:
                summary += "\n\nCandidate supply\n" + supply
            return summary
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
        for lead in leads:
            lines.append(f"Trial {lead['id']}. {QUALIFICATION[lead['status']][0]}")
        if active:
            lines.append(
                f"Latest open {active['stage']} bank against {active['release'][:8]}: {active['pairs']}/{active['goal']} paired deals."
            )
        if latest and latest["state"] != "running":
            lines.append(f"Worker status: {latest['state']} ({latest['detail']}).")
        pilot = model_review.summary(home, end)
        return "\n".join([*lines, *([pilot] if pilot else [])]) or "No paired bank had closed by this checkpoint."


def record_qualification(db, trial, status, evidence, outcome=None, next_step=None):
    """Keep one resumable qualification per replicated lead across scheduled checkpoints."""
    if (outcome is not None or next_step is not None) and not (
        outcome and outcome.strip() and next_step and next_step.strip()
    ):
        raise ValueError("A report note needs both an outcome and a next step")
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
            "SELECT status,evidence,time FROM dispositions WHERE trial=? ORDER BY time DESC LIMIT 1",
            (trial,),
        ).fetchone()
        same = latest and (latest["status"], latest["evidence"]) == (status, evidence)
        if same:
            if outcome is None:
                return
            previous = db.execute(
                "SELECT outcome,next_step FROM qualification_notes WHERE trial=? AND time=?",
                (trial, latest["time"]),
            ).fetchone()
            if previous and tuple(previous) == (outcome, next_step):
                return
        if status == "qualifying" and latest and not same:
            raise ValueError(f"Qualification already recorded. Resume or review {latest[1]}")
        recorded = time.time()
        db.execute("INSERT INTO dispositions VALUES(?,?,?,?)", (trial, status, evidence, recorded))
        if outcome is not None:
            db.execute("INSERT INTO qualification_notes VALUES(?,?,?,?)",
                       (trial, recorded, outcome, next_step))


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
    queue = sub.add_parser("prepare-queue", help="Import waiting proposals and prescreen the next discoveries")
    queue.add_argument("--inventory-only", action="store_true", help="Read eligibility without importing or running games")
    note = sub.add_parser("record-qualification")
    note.add_argument("--trial", required=True, type=int)
    note.add_argument(
        "--status", required=True, choices=["qualifying", "not-qualified", "qualified", "released"]
    )
    note.add_argument(
        "--evidence", required=True, help="Durable qualification report, PR or deployment reference"
    )
    note.add_argument("--outcome", help="One reader-facing sentence with the observed result")
    note.add_argument("--next-step", help="The next concrete action or approval for this candidate")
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
    elif args.action == "prepare-queue":
        print(wire(prepare_queue(args.home, inventory_only=args.inventory_only)))
    elif args.action == "report":
        print(report(args.home, args.before, prose=args.prose))
    elif args.action == "record-qualification":
        with closing(connect(args.home)) as db:
            record_qualification(db, args.trial, args.status, args.evidence, args.outcome, args.next_step)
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
