"""Screen the installed Callisto policies with synthetic four-seat deals; write local leads."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import sys
import time

from campaign import HERE, SETUP, dump, read
sys.path.insert(0, str(HERE.parent / "ongoing"))
from paired_compute import PairEngine

# Each family addresses a different decision. Sweep whole-game ideas first, then timing.
FAMILIES = {
    "bid-past-rival": [3, 6, 1, 9],
    "commodity-pay-now": [12, 25, 5, 50],
    "expansion-card-before-attack": [50, 65, 35, 80],
    "peaceful-market": [55, 70, 40, 85],
    "cash-card-surplus": [25, 40, 12, 60],
    "card-cash-reserve": [30, 50, 15, 65],
    "after-tied-rival": [1],
}
SCREEN = 32


def proposals():
    for tier in range(max(map(len, FAMILIES.values()))):
        for epoch in (None, 1, 2, 3):
            for family, limits in FAMILIES.items():
                if tier < len(limits):
                    yield dict(family=family, threshold=limits[tier], **({"epoch":epoch} if epoch else {}))


def valid(receipt, req):
    return (all(receipt[k] == req[k] for k in ("game", "rule", "market", "version")) and
            all(len(receipt[k]) == 64 for k in ("controlDigest", "candidateDigest")) and
            all(0 <= receipt[k] <= 1 for k in ("candidate", "control")) and
            (bool(receipt["first"]) or receipt["candidateDigest"] == receipt["controlDigest"]))


def candidate_name(rule):
    stem = "".join(x.title() for x in rule["family"].split("-"))
    return f"Challenger{stem}{rule['threshold']}Epoch{rule.get('epoch', 'All')}"


def offer(directory, rule, db):
    name = candidate_name(rule)
    path = directory / (name + ".java")
    probe = path.with_suffix(".probe.json")
    if not probe.exists():
        row = db.execute("""SELECT json_extract(receipt,'$.game.seed'), json_extract(receipt,'$.game.seat')
                            FROM pairs WHERE rule=? AND changed ORDER BY delta DESC,idx LIMIT 1""",
                         (dump(rule),)).fetchone()
        if row:
            draft_probe = probe.with_suffix(".pending")
            draft_probe.write_text(dump(dict(seed=row[0], seat=row[1])))
            draft_probe.replace(probe)
    if path.exists():
        return
    quoted = json.dumps(dump(rule))
    title = {
        "bid-past-rival":"Outbid a predictable rival for a contested market",
        "commodity-pay-now":"Cash in a commodity when its payout beats rival income",
        "expansion-card-before-attack":"Buy an expansion card before a risky attack",
        "peaceful-market":"Prefer a peaceful market to a risky attack",
        "cash-card-surplus":"Buy a card from spare cash",
        "card-cash-reserve":"Protect cash before buying a card",
        "after-tied-rival":"Yield turn position to a tied rival",
    }[rule["family"]]
    draft = path.with_suffix(".pending")
    draft.write_text(f'''/** {title}. */
public final class {name} implements ChallengerPolicy {{
    private static final com.fasterxml.jackson.databind.JsonNode RULE = rule();
    private static com.fasterxml.jackson.databind.JsonNode rule() {{
        try {{ return CampaignArena.JSON.readTree({quoted}); }}
        catch (java.io.IOException error) {{ throw new ExceptionInInitializerError(error); }}
    }}
    public String apply(ReleasedHard.Decision work, String baseline) {{
        return ResearchPair.choose(RULE, work, baseline);
    }}
}}
''')
    draft.replace(path)


def connect(root):
    db = sqlite3.connect(root / "scouts.sqlite3", timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS pairs(rule TEXT, idx INTEGER, changed INTEGER, delta REAL,
            time REAL, receipt TEXT, PRIMARY KEY(rule,idx));
        CREATE TABLE IF NOT EXISTS screens(rule TEXT PRIMARY KEY, gain REAL, changes INTEGER, closed REAL);
    """)
    return db


async def screen(root, cfg, registered, capacity, directory, limit=None):
    db = connect(root)
    command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=20",
               "-o", "ServerAliveCountMax=3", "--", registered["host"], shlex.quote(registered["worker"])]
    lanes = [PairEngine(command, valid) for _ in range(capacity)]
    try:
        for rule in proposals():
            key = dump(rule)
            closed = db.execute("SELECT gain,changes FROM screens WHERE rule=?", (key,)).fetchone()
            if closed:
                if closed[0] > 0 and closed[1] >= 3:
                    offer(directory, rule, db)
                continue
            done = {r[0] for r in db.execute("SELECT idx FROM pairs WHERE rule=?", (key,))}
            pending = [i for i in range(SCREEN) if i not in done]
            indices = iter(pending if limit is None else pending[:limit])

            async def run(lane):
                for i in indices:
                    seed = int(hashlib.sha256(dump(["scout-v1", cfg["runtime"], key, i]).encode()).hexdigest()[:15],16)
                    req = dict(game=dict(SETUP, seat=i%4, seed=seed), rule=rule,
                               version=cfg["version"], market=cfg["market"])
                    result = await lane.play(req)
                    if result["asset"] != cfg["assets"]:
                        raise ValueError("The installed scout returned a different Hard model")
                    with db:
                        db.execute("INSERT INTO pairs VALUES(?,?,?,?,?,?)",
                                   (key, i, bool(result["first"]), result["candidate"]-result["control"],
                                    time.time(), dump(result)))
            # An occupied lease or disconnected host leaves unfinished indices for the next tick.
            results = await asyncio.gather(*(run(lane) for lane in lanes), return_exceptions=True)
            total, gain, changed = db.execute("SELECT count(*),avg(delta),sum(changed) FROM pairs WHERE rule=?",
                                               (key,)).fetchone()
            if total == SCREEN:
                with db:
                    db.execute("INSERT INTO screens VALUES(?,?,?,?)", (key,gain,changed,time.time()))
                if gain > 0 and changed >= 3:
                    offer(directory, rule, db)
            if total < SCREEN or limit is not None:
                if any(isinstance(r, Exception) for r in results):
                    raise RuntimeError("A Callisto lease ended; completed scout receipts are saved")
                return
    finally:
        await asyncio.gather(*(lane.close() for lane in lanes))
        db.close()


def main():
    import fcntl
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook",type=Path)
    parser.add_argument("--limit",type=int)
    args = parser.parse_args()
    root = args.notebook.resolve()
    cfg = read(Path(read(root/"paired-worker.json")["home"]) / "study.json")
    registered = read(root/"paired/remote-runtimes"/cfg["runtime"]/"parity.json")
    if registered["runtime"] != cfg["runtime"]:
        raise ValueError("Callisto parity belongs to a different release")
    exploration = root/"exploration"
    exploration.mkdir(exist_ok=True)
    inbox = exploration/"scouts"
    inbox.mkdir(exist_ok=True)
    with (exploration/"scout.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        asyncio.run(screen(exploration, cfg, registered, 2, inbox, args.limit))
        with connect(exploration) as db:
            closed = db.execute("SELECT count(*) FROM screens").fetchone()[0]
        if closed == len(list(proposals())):
            (exploration / "scouts-complete").touch()


if __name__ == "__main__":
    main()
