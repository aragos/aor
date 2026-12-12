"""Independently scheduled discovery investigators sharing the paired simulation queue."""
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from . import checkpoints, delivery, paired_bridge, store


STRATEGIES = {
    "turn-order": (("after-tied-rival", "bid-past-rival"), "Compare first access and eventual retention of "
                   "the target market, including when moving later costs attack odds."),
    "markets": (("peaceful-market",), "Compare income and exposure of a peaceful market with attacking for position."),
    "expansion-cards": (("expansion-card-before-attack",), "Compare the value of an expansion card with the "
                        "tokens and market access forgone."),
    "treasury": (("card-cash-reserve", "cash-card-surplus"), "Compare optional purchases against the cash "
                 "needed for stabilization and future bids."),
    "commodities": (("commodity-pay-now",), "Compare paying now with waiting for improved holdings "
                    "or a less favorable payout for rivals."),
    "agreements": (("payout-return-floor",), "Compare accepting or declining a transfer with the "
                   "opportunity to secure a market or finance the next bid."),
}


def replay_examples(home, assignment, queue, strategy):
    """Give each lane reproducible closed controls on setups where it still has an untested rule family."""
    path = assignment / "fixtures.json"
    if path.exists():
        return
    with closing(sqlite3.connect((home / "research.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        tested = set(db.execute("SELECT setup,json_extract(rule,'$.family') FROM proposals"))
        sources = db.execute("""SELECT p.setup,MAX(t.id) FROM trials t JOIN proposals p ON p.id=t.proposal
            WHERE t.stage='discovery' AND t.closed IS NOT NULL AND t.runtime=? AND t.release=?
            GROUP BY p.setup""", (queue["runtime"], queue["release"])).fetchall()
        examples = []
        for setup, trial in sorted(sources, key=lambda row: hashlib.sha256((assignment.name + row[0]).encode()).digest()):
            untried = [family for family in STRATEGIES[strategy][0] if (setup, family) not in tested]
            if not untried:
                continue
            # Select the seat and deal by assignment identity, independently of both arm outcomes.
            index = int.from_bytes(hashlib.sha256(f"{assignment.name}/{trial}".encode()).digest()[:4], "big")
            row = db.execute("SELECT b.receipt FROM pairs b JOIN trials t ON t.id=b.trial "
                             "WHERE b.trial=? AND b.idx=(? % t.goal)", (trial, index)).fetchone()
            if row:
                receipt = json.loads(row[0])
                examples.append(dict(sourceTrial=trial, untestedFamilies=untried,
                                     request={key: receipt[key] for key in ("game", "market", "version", "rule")},
                                     controlDigest=receipt["controlDigest"]))
            if len(examples) == 4:
                break
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(examples, indent=2) + "\n")
    pending.replace(path)


def queue_snapshot(marker, directory):
    # Dispatchers share a short lookup. The prescreen job may be replaying a long game.
    cache = directory / "inventory.json"
    with (directory / "inventory.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if cache.exists() and 0 <= time.time() - cache.stat().st_mtime < 20:
            return json.loads(cache.read_text())
        queue = paired_bridge.prepare_queue(marker, inventory_only=True)
        pending = cache.with_suffix(".tmp")
        pending.write_text(json.dumps(queue))
        pending.replace(cache)
        return queue


def parallel_home(path):
    marker = paired_bridge.marker(path)
    if not marker:
        return None
    home = Path(marker["home"])
    config = home / "schedule.json"
    schedule = json.loads(config.read_text()) if config.is_file() else {}
    if not (schedule.get("automaticFollowUp") and schedule.get("parallelDiscovery")):
        return None
    directory = home / "parallel-discovery"
    directory.mkdir(mode=0o700, exist_ok=True)
    return marker, home, directory


def prescreen(path):
    state = parallel_home(path)
    if state:
        marker, _, _ = state
        paired_bridge.prepare_queue(marker)


def investigate(path, strategy):
    state = parallel_home(path)
    if not state:
        return
    marker, home, directory = state
    with (directory / (strategy + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        queue = queue_snapshot(marker, directory)
        ready = len(queue["ready"])
        if not queue["runtime"] or ready > queue["refillAt"] or ready + len(queue["pending"]) >= queue["target"]:
            return
        thread = "private-parallel-discovery:" + strategy
        prefix = f"campaign-{strategy}-{queue['runtime']}-"
        hour = datetime.now(timezone.utc).strftime("%Y-%m-%dT%HZ")
        slot = f"{prefix}{hour}-{queue['lastDiscovery']}"
        with closing(store.connect(path)) as db:
            db.execute(delivery.OUTBOX)
            unfinished = db.execute("SELECT slot FROM deliveries WHERE thread=? AND slot GLOB ? "
                                    "AND state IN ('ready','researching') ORDER BY rowid LIMIT 1",
                                    (thread, prefix + "*")).fetchone()
            if unfinished:
                slot = unfinished["slot"]
            # Each independent lane owns a share of the deficit, even on simultaneous startup.
            count = (queue["target"] - ready + len(STRATEGIES) - 1) // len(STRATEGIES)
            families, question = STRATEGIES[strategy]
            body = (f"Investigate {', '.join(families)}. {question} Submit up to {count} distinct, previously "
                    f"untested candidates in this strategy on release {queue['release']}. Start with the best "
                    "documented matched seat replay and its counterplay. Submit the first supported "
                    "candidate immediately, then play matched continuations for the rest. If the documented "
                    "position is exhausted, play a fresh seat position or fork a different observed decision "
                    "with a new counterplay before closing the assignment. Use an untried "
                    "setup when a specific option changes this decision. Record the reason for each test. "
                    "Vary thresholds only when a witnessed decision distinguishes them. "
                    "Finish once these candidates have passed screening or started, the reserve is full, "
                    "or the evidence runs out. Record IDs and shortfalls.")
            guidance = (f"You own discovery only for {strategy}. The paired home is {home}, the shared "
                        f"notebook is {path}. Read {home}/worker/OPERATIONS.md for rule encodings. Work "
                        f"in {directory}/{slot}/ for private artifacts. Start with fixtures.json for "
                        "available closed deals on untried setups. Use the registered ReviewReplay adapter "
                        "or the seat referee to compare actual choices. The fixture's original rule identifies "
                        "the source comparison. Use your assigned family for new hypotheses. Use unique names prefixed with "
                        f"{slot} for seat forks, notebook topics and inbox files. Write each proposal "
                        "atomically to inbox/. The dedicated prescreen job imports and tests submissions "
                        "every 30 seconds. Continue your next counterplay while it runs. Read the .accepted "
                        "or .error receipt, proposal_screens and trials for your exact rules and setups. "
                        "The ledger deduplicates them. If the runtime "
                        "changes, finish this assignment and leave the new baseline to the next poll. Explore from the "
                        "acting seat's information. Put suggestions for new rule families in your work "
                        "record. The central checkpoint owns engine edits, runtime publication, independent "
                        "qualification and release. The simulation worker owns open trial banks.")
            assignment = directory / slot
            assignment.mkdir(mode=0o700, exist_ok=True)
            replay_examples(home, assignment, queue, strategy)
            checkpoints.private_checkpoint(db, path, thread, slot, body, guidance=guidance)
