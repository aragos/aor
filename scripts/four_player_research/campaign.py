"""Run, resume and inspect a preregistered four-player factorial campaign."""
import argparse
import asyncio
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import secrets
import signal
import sqlite3
import sys
import time
from pathlib import Path

from analysis import ARMS, read_deals, summarize

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CONFIGS = ("balanced", "guarded", "bold")
STAGES = ("development", "primary", "mixed", "adopting", "replication", "proxy")
BANK = {stage: index for index, stage in enumerate(STAGES)}
BLOCK = 16


def save(db, key, value):
    db.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value, sort_keys=True)))
    db.commit()


def get(db, key):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return None if row is None else json.loads(row[0])


def artifact_hashes(paths):
    files = [p for root in paths for p in ([root] if root.is_file() else sorted(root.rglob("*")))
             if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
    if any(not p.exists() for p in paths):
        raise ValueError("A frozen input is missing")
    def digest(path):
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1048576), b""):
                h.update(chunk)
        return h.hexdigest()
    return {str(p.resolve()): digest(p) for p in files}


def initialize(db, args):
    root_inputs = [HERE / name for name in ("analysis.py", "campaign.py", "PREREGISTRATION.md")]
    if not args.runner:
        classes = Path(os.environ.get("AOR_ARENA_CLASSES", ROOT / ".aor-training/four-player-classes"))
        libs = Path(os.environ.get("AOR_SERVER_LIB", ROOT / "server/build/install/server/lib"))
        if not (libs / "ai-jvm.jar").is_file() and "AOR_SERVER_LIB" not in os.environ:
            libs = ROOT.parent / "agent-strategy-lab/server/build/install/server/lib"
        root_inputs.extend([HERE / "arena.sh", classes, libs,
            ROOT / "web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"])
        root_inputs.extend(sorted(HERE.glob("*.java")))
    inputs = root_inputs + ([Path(args.runner).resolve()] if args.runner else []) + args.freeze
    frozen = {"deadline": dt.datetime.fromisoformat(args.deadline.replace("Z", "+00:00")).timestamp(),
              "inputs": artifact_hashes(inputs),
              "cmd": [str(Path(args.runner).resolve())] if args.runner else
                     ["bash", str(HERE / "arena.sh"), "run"],
              "workers": args.workers}
    if args.workers < 1:
        raise ValueError("Worker count must be positive")
    previous = get(db, "frozen")
    if previous is not None and previous != frozen:
        raise ValueError("Frozen deadline, worker count, command or artifact differs from initial run")
    if previous is None:
        with db:
            db.executemany("INSERT INTO meta VALUES(?,?)", [(k, json.dumps(v, sort_keys=True))
                for k, v in (("frozen", frozen), ("offset", secrets.randbelow(1 << 46)))])
    return frozen


def job(offset, stage, idx, config, roster, arm):
    # Invertible operations on 46 bits keep all banks distinct in java.util.Random's 48-bit state.
    # The high bit separates this campaign from historical 32-bit studies and smoke seeds.
    value = (offset + BANK[stage] * 100000 + idx) % (1 << 46)
    value ^= value >> 19
    value = (value * 0x1E35A7BD) % (1 << 46)
    value ^= value >> 15
    seed = (1 << 46) + value
    return {"seed": seed, "seat": idx % 4, "map": ("standard", "european")[idx // 4 % 2],
            "drawThree": bool(idx // 8 % 2), "configuration": config, "roster": roster,
            "bids": arm[0] == "1", "follow": arm[1] == "1"}


def validate(req, result):
    if not isinstance(result, dict) or any(result.get(k) != v for k, v in req.items()):
        raise ValueError(f"Runner response does not match request identity: {req} {str(result)[:256]}")
    val = result.get("winShare")
    if (result.get("error") or not isinstance(val, (int, float)) or isinstance(val, bool)
            or val not in (0, 0.25, 1/3, 0.5, 1) or result.get("steps", 0) <= 0
            or result.get("finished") is False):
        raise ValueError(f"Invalid terminal receipt: {str(result)[:256]}")


class Arena:
    def __init__(self, cmd, log):
        self.cmd = cmd
        self.log = log
        self.worker = None

    async def game(self, req):
        if self.worker is None:
            self.worker = await asyncio.create_subprocess_exec(*self.cmd,
                cwd=ROOT, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=self.log, start_new_session=True, limit=1048576)
        self.worker.stdin.write(json.dumps(req).encode()+b"\n")
        await self.worker.stdin.drain()
        raw = await asyncio.wait_for(self.worker.stdout.readline(), timeout=300)
        if not raw:
            raise RuntimeError("Runner exited before a complete JSONL receipt; inspect arena stderr")
        result = json.loads(raw)
        validate(req, result)
        return result

    async def close(self):
        if self.worker:
            pid = self.worker.pid
            with contextlib.suppress(ProcessLookupError):
                os.killpg(pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(self.worker.wait(), timeout=3)
            except asyncio.TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(pid, signal.SIGKILL)
                await self.worker.wait()
            self.worker = None


async def stage_games(db, pool, label, size, configs, offset, deadline):
    stage = "development" if label == "calibration" else label
    roster = stage if stage in ("mixed", "adopting", "proxy") else "released"
    done = set(db.execute("SELECT idx,config,arm FROM results WHERE stage=? AND roster=?",
                          (stage,roster)))
    keys = ((idx, config, arm) for idx in range(size) for config in configs for arm in ARMS
            if (idx, config, arm) not in done)
    save(db, "active", {"label": label, "target": size, "configs": configs, "roster": roster})

    async def play(arena):
        for idx, config, arm in keys:
            req = job(offset, stage, idx, config, roster, arm)
            for attempt in range(3):
                try:
                    result = await arena.game(req)
                    break
                except (OSError, ValueError, RuntimeError, asyncio.TimeoutError) as exc:
                    print(f"{dt.datetime.now(dt.timezone.utc)} retry {attempt+1} {req}: {exc}",
                          file=sys.stderr, flush=True)
                    await arena.close()
                    if attempt == 2:
                        raise RuntimeError(f"Runner failed three times for {req}") from exc
            db.execute("INSERT INTO results VALUES(?,?,?,?,?,?,?)",
                (stage,idx,config,roster,arm,json.dumps(result,separators=(",",":")),time.time()))
            db.commit()

    tasks = [asyncio.create_task(play(arena)) for arena in pool]
    try:
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=max(0, deadline-time.time()))
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def fixed_targets(seconds_left, calibration_seconds):
    # Capacity unit is a quartet of four complete games for one configuration.
    cap = max(0., seconds_left) * (48/max(0.001, calibration_seconds)) * 0.8
    def allot(frac):
        return min(32768, int(cap*frac // BLOCK)*BLOCK)
    return {"development": min(512, BLOCK+allot(0.12/3)),
            **{name: n if n >= 32 else 0 for name,n in
               ((name, allot(frac)) for name,frac in
                (("primary",0.58),("mixed",0.09),("adopting",0.09),("replication",0.12),("proxy",0.08)))}}


async def run(db, args):
    frozen = initialize(db, args)
    deadline = frozen["deadline"]
    offset = get(db,"offset")
    if get(db,"finished") or time.time() >= deadline:
        return
    with (args.output / "arena-stderr.log").open("ab") as log:
        pool = [Arena(frozen["cmd"], log) for _ in range(args.workers)]
        try:
            targets = get(db,"targets")
            if targets is None:
                first = get(db,"calibration_start")
                if first is None:
                    first = time.time()
                    save(db,"calibration_start",first)
                await stage_games(db, pool, "calibration", BLOCK, CONFIGS, offset, deadline)
                elapsed = time.time()-first
                targets = fixed_targets(deadline-time.time(),elapsed)
                save(db,"calibration_seconds",elapsed)
                save(db,"targets",targets)
            config = get(db,"selected")
            if not config:
                await stage_games(db,pool,"development",targets["development"],CONFIGS,offset,deadline)
                scores = {c: max(s["estimate_pp"] for key,s in
                    summarize(read_deals(db, "development", c, "released"))["contrasts"].items()
                    if key in ("10-00", "01-00", "11-00")) for c in CONFIGS}
                config = max(CONFIGS, key=scores.__getitem__)
                save(db,"development_scores",scores)
                save(db,"selected",config)
            for s in STAGES[1:]:
                if not get(db, "done_"+s) and targets[s]:
                    await stage_games(db,pool,s,targets[s],[config],offset,deadline)
                    save(db,"done_"+s,True)
            save(db,"finished",True)
            save(db,"active",None)
        except asyncio.TimeoutError:
            save(db,"deadline_reached",True)
        finally:
            await asyncio.gather(*(a.close() for a in pool))


def status(db):
    now = time.time()
    rows = db.execute("SELECT stage,config,roster,count(*),min(completed),max(completed) "
                      "FROM results GROUP BY stage,config,roster")
    return {"as_of_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "active": get(db,"active"), "targets": get(db,"targets"), "selected": get(db,"selected"),
            "finished": bool(get(db,"finished")), "deadline_reached":
            now >= get(db,"frozen")["deadline"] if get(db,"frozen") else False,
            "completed_games": [{"stage": s, "config": c, "roster": r, "games": n,
                                 "first": f, "last": l} for s,c,r,n,f,l in rows]}


def report(db):
    result = status(db)
    base = get(db,"selected")
    if not base:
        return result
    results = result["analysis"] = {}
    for stage in STAGES:
        if stage != "development" and not get(db,"done_"+stage):
            continue
        configs = CONFIGS if stage == "development" else [base]
        roster = stage if stage in ("mixed","adopting","proxy") else "released"
        for config in configs:
            stats = summarize(read_deals(db,stage,config,roster))
            if stage in ("primary","replication") and stats["pairs"] >= 256:
                stats["primary_arms"] = {k:{
                    "positive_adjusted": v["family_lower_pp"] > 0,
                    "practical_target": v["family_lower_pp"] > 0 and v["estimate_pp"] >= 1}
                    for k,v in stats["contrasts"].items() if k in ("10-00","01-00","11-00")}
            results[f"{stage}/{config}"] = stats
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("run","status","report"))
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--deadline",default="2026-12-07T14:27:43Z")
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--runner",help="Persistent executable reading/writing one JSON object per line")
    p.add_argument("--freeze",type=Path,action="append",default=[])
    args = p.parse_args()
    args.output = args.output.resolve()
    if args.operation == "run":
        args.output.mkdir(parents=True,exist_ok=True)
        with (args.output / "writer.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with contextlib.closing(sqlite3.connect(args.output / "campaign.sqlite3")) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.executescript("""CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS results(stage TEXT,idx INTEGER,config TEXT,roster TEXT,
                    arm TEXT,result TEXT NOT NULL,completed REAL NOT NULL,
                    PRIMARY KEY(stage,idx,config,roster,arm));""")
                asyncio.run(run(db,args))
                print(json.dumps(report(db),indent=2))
    else:
        uri = (args.output / "campaign.sqlite3").as_uri()+"?mode=ro"
        with contextlib.closing(sqlite3.connect(uri,uri=True)) as db:
            print(json.dumps((report if args.operation=="report" else status)(db),indent=2))


if __name__ == "__main__":
    main()
