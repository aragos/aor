"""Run the frozen learning, single-turn validation and full-game confirmation in order."""
import argparse
import asyncio
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import sqlite3
import time
from pathlib import Path

from learn import ARMS, FEATURES, confirm, enabled, fit, validate


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STAGES = ("training", "validation", "confirmation", "diagnostic")
SIZES = {"training": 1024, "validation": 512, "confirmation": 2048, "diagnostic": 2}
TURNS = (1, 2, 3, 4, 5, 6, 8, 10)
DEADLINE = dt.datetime.fromisoformat("2026-12-07T14:27:43+00:00").timestamp()


def check(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def frozen(config, env):
    lib = Path(env["AOR_SERVER_LIB"]).resolve()
    build = Path(env["AOR_TURN_BUILD"]).resolve()
    jdk = Path(env["AOR_JDK"]).resolve()
    files = list(lib.glob("*.jar")) + list((build / "classes").glob("*.class"))
    for needed in (lib/"core-jvm.jar", lib/"ai-jvm.jar", build/"classes/TurnArena.class"):
        check(needed in files, f"Missing frozen runtime input {needed}")
    files.extend([jdk/"release", jdk/"bin/java", build/"TurnArena.java",
                  ROOT/"web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"])
    files.extend(HERE/name for name in ("study.py","learn.py","LEARNING.md","TurnPolicy.java",
                                         "turn_arena.sh","derive_turn_arena.py"))
    return {"configuration": config, "limitUTC": "2026-12-07T14:27:43Z", "workers": 1,
            "sampleSizes": SIZES, "seedBase": 1 << 45, "hashes": {str(p): digest(p) for p in sorted(files)}}


def job(stage, idx, arm, config, gate):
    block = 1 << 43
    seed = (1 << 45) + STAGES.index(stage)*block + (20971531*idx + 82039) % block
    req = {"seed": seed, "configuration": config, "roster": "released", "seat": idx % 4,
           "drawThree": bool(idx // 8 % 2), "map": ("standard","european")[idx//4 % 2],
           "bids": arm[0] == "1", "follow": arm[1] == "1"}
    if gate is None:
        req["targetTurn"] = TURNS[(idx//16 + idx%16) % len(TURNS)]
    else:
        req["gate"] = gate
    return req


def accept(req, g):
    for k in ("seed", "configuration", "roster", "map", "seat", "bids", "follow", "drawThree"):
        check(g.get(k) == req[k], f"Game identity mismatch in {k}")
    scores = g["scores"]
    check(len(scores) == 4 and g["steps"] > 0 and g["turns"] > 0, "Incomplete result")
    top = max((s for s in scores if s is not None), default=None)
    winners = [i for i,s in enumerate(scores) if s is not None and s == top]
    check(winners == g["winners"], "Winner list differs from scores")
    share = 1 / len(winners) if req["seat"] in winners else 0
    check(g["winShare"] == share and len(g["commandDigest"]) == 64, "Bad terminal receipt")
    chosen = g["turnGates"]
    turn = req.get("targetTurn")
    check(g["targetTurn"] == turn, "Different sampled turn")
    if turn is not None:
        check(len(chosen) <= 1 and (not chosen or chosen[0]["turn"] == turn), "Off-turn effect")
        check(g["turnContext"] == (chosen[0]["context"] if chosen else None) and
              g["targetPrefix"] == (chosen[0]["preDigest"] if chosen else None), "Target context drift")
    for decision in chosen:
        ctx = decision["context"]
        check(set(ctx) == set(FEATURES) and all(math.isfinite(v) for v in ctx.values()),
              "Unknown or nonfinite gate features")
        check(ctx["turn"] == decision["turn"] and len(decision["preDigest"]) == 64, "Bad gate prefix")
        for key, mask, actual in (("bid","bids","bidEnabled"), ("follow","follow","followEnabled")):
            expected = req[mask] and (turn is not None or enabled(req["gate"][key], ctx))
            check(decision[actual] == expected, "Java and Python gate disagreement")
    if not req["bids"]:
        check(not g["overrides"].get("buy-tokens"), "Disabled bid changed")
    if not req["follow"]:
        check(not g["overrides"].get("expand"), "Disabled route changed")


def bank_rows(db, stage, expected):
    rows = []
    h = hashlib.sha256()
    for idx in range(expected):
        by_arm = dict(db.execute("SELECT arm,data FROM games WHERE stage=? AND idx=?", (stage, idx)))
        check(set(by_arm) == set(ARMS), "Incomplete four-arm deal")
        receipts = [json.loads(by_arm[a]) for a in ARMS]
        for arm in ARMS:
            h.update((by_arm[arm] + "\n").encode())
        if stage != "confirmation":
            common = [(g["targetPrefix"], g["turnContext"]) for g in receipts]
            check(all(x == common[0] for x in common), "Arms disagree before intervention")
            if common[0][0] is None:
                check(len({g["commandDigest"] for g in receipts}) == 1, "Unreached turn changed play")
        rows.append((idx, receipts[0]["turnContext"], [g["winShare"] for g in receipts]))
    return rows, h.hexdigest()


def write_once(db, output, key, obj):
    payload = wire(obj)
    existing = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    if existing:
        check(existing[0] == payload, f"Sealed {key} differs from recorded value")
    else:
        with db:
            db.execute("INSERT INTO meta VALUES(?,?)", (key, payload))
    target = output / (key + ".json")
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n")
    tmp.replace(target)


def load(db, key):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


async def run(output, config, env, diagnostic):
    output.mkdir(parents=True,exist_ok=True)
    with (output/"writer.lock").open("a") as lock, (output/"arena.err.log").open("a") as log:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = sqlite3.connect(output/"study.sqlite3")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS games(stage TEXT,idx INTEGER,arm TEXT,data TEXT NOT NULL,"
                   "PRIMARY KEY(stage,idx,arm))")
        write_once(db,output,"freeze",dict(frozen(config,env),diagnostic=diagnostic))
        if load(db,"result"):
            return
        proc = await asyncio.create_subprocess_exec("bash", str(HERE/"turn_arena.sh"), "run",
                   env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=log)
        try:
            for stage in (("diagnostic",) if diagnostic else STAGES[:3]):
                gate = None if stage != "confirmation" else load(db, "learned")["gate"]
                for idx in range(SIZES[stage]):
                    for arm in ARMS:
                        if db.execute("SELECT 1 FROM games WHERE stage=? AND idx=? AND arm=?",
                                      (stage,idx,arm)).fetchone():
                            continue
                        remaining = DEADLINE - time.time()
                        if remaining <= 0:
                            print("UTC deadline reached; unfinished stage is inconclusive.", flush=True)
                            return
                        req = job(stage,idx,arm,config,gate)
                        proc.stdin.write((wire(req)+"\n").encode())
                        await proc.stdin.drain()
                        try:
                            line = await asyncio.wait_for(proc.stdout.readline(), timeout=min(180,remaining))
                        except asyncio.TimeoutError:
                            if time.time() >= DEADLINE:
                                return
                            raise RuntimeError("A single bounded game exceeded 180 seconds")
                        check(line, "Game worker exited; consult arena.err.log")
                        result = json.loads(line)
                        accept(req,result)
                        with db:
                            db.execute("INSERT INTO games VALUES(?,?,?,?)",(stage,idx,arm,wire(result)))
                    if (idx+1)%128 == 0:
                        print(f"{stage} {idx+1}/{SIZES[stage]} paired deals", flush=True)
                rows, signature = bank_rows(db,stage,SIZES[stage])
                if stage == "training":
                    gate, training = fit(rows)
                    write_once(db,output,"learned",dict(training,gate=gate,bankSHA256=signature))
                    if all(rule == {"constant": False} for rule in gate.values()):
                        write_once(db,output,"result",{"status":"both learned gates always abstain",
                                   "wholeGameTransfer":"identical to released by construction"})
                        return
                elif stage == "validation":
                    report = validate(rows, load(db,"learned")["gate"])
                    write_once(db,output,"validation",dict(report,bankSHA256=signature))
                elif stage == "confirmation":
                    report = confirm(rows,load(db,"validation"))
                    write_once(db,output,"result",dict(report,bankSHA256=signature))
                elif diagnostic:
                    write_once(db,output,"diagnostic",{"games":len(rows)*4,"bankSHA256":signature})
        finally:
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()
            db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","diagnose","status"))
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--main-db",type=Path,help="Main study ledger containing its locked development choice")
    p.add_argument("--config",choices=("guarded","balanced","bold"))
    a = p.parse_args()
    if a.mode == "status":
        db = sqlite3.connect((a.output/"study.sqlite3").resolve().as_uri()+"?mode=ro", uri=True)
        counts = dict(db.execute("SELECT stage,count(*) FROM games GROUP BY stage"))
        print(wire({"bankReceipts":counts,"deadlineReached":time.time() >= DEADLINE,"result":load(db,"result")}))
        return
    if a.mode == "run":
        check(a.main_db, "Supply the main study ledger so the development choice can be verified")
        with sqlite3.connect(a.main_db.resolve().as_uri()+"?mode=ro", uri=True) as source:
            selected = load(source, "selected")
        check(selected in ("balanced","guarded","bold") and a.config in (None, selected),
              "Main study development choice unavailable or mismatched")
        a.config = selected
    check(a.config, "Specify the diagnostic planner configuration")
    env = os.environ.copy()
    for key in ("AOR_SERVER_LIB", "AOR_TURN_BUILD", "AOR_JDK"):
        check(key in env, f"Explicit {key} is required for exact runtime identity")
    out = a.output / "diagnostics" if a.mode == "diagnose" else a.output
    asyncio.run(run(out,a.config,env,a.mode == "diagnose"))


if __name__ == "__main__":
    main()
