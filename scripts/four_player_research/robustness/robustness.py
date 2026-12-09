"""Measure fixed intervention strengths against one released baseline on fresh paired deals."""
import argparse
import asyncio
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import NormalDist, mean, variance
import sqlite3
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from campaign import Arena, CONFIGS, artifact_hashes, get, save

CELLS = tuple(range(16))
TIERS = (1024, 2048, 4096)
ARMS = ("10", "01", "11")
MODES = (("balanced", "00"),) + tuple((c, a) for c in CONFIGS for a in ARMS)
NORMAL = NormalDist()


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def request(idx, config, arm):
    mask = (1 << 44) - 1
    value = ((idx + 0x3AB720C541) * 0x5DEECE66D) & mask
    value ^= value >> 19
    seed = (1 << 47) + (1 << 44) + value
    return {"seed": seed, "configuration": config, "bids": arm[0] == "1",
            "follow": arm[1] == "1", "seat": idx % 4,
            "map": ("standard", "european")[idx // 4 % 2],
            "drawThree": bool(idx // 8 % 2), "roster": "released"}


def timing(main_db, workers, now):
    frozen = get(main_db, "frozen")
    if not frozen or workers < 1:
        raise ValueError("A frozen main campaign and positive worker count are required")
    totals = main_db.execute("SELECT COUNT(*), MIN(completed), MAX(completed) FROM results").fetchone()
    recent = main_db.execute("""SELECT COUNT(*), MIN(completed), MAX(completed) FROM
        (SELECT completed FROM results ORDER BY completed DESC LIMIT 4096)""").fetchone()

    def rate(row):
        count, start, end = row
        return (count - 1) / (end - start) if count >= 2 and end > start else 0

    effective = 0.75 * min(rate(totals), rate(recent)) * min(1, workers / frozen["workers"])
    seconds = max(0, frozen["deadline"] - now - 120)
    durations = {str(k): k * len(MODES) / effective if effective else None for k in TIERS}
    fits = [k for k in TIERS if durations[str(k)] is not None and durations[str(k)] <= seconds]
    return {"main_finished": bool(get(main_db, "finished")), "main_games": totals[0],
            "tier": max(fits, default=0), "decision_time": now, "deadline": frozen["deadline"],
            "allocated_seconds": seconds, "lifetime_games_per_second": rate(totals),
            "recent_games_per_second": rate(recent), "budget_games_per_second": effective,
            "tier_seconds": durations, "workers": workers}


def source_digest(frozen):
    return hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()


def prepare_environment(main, frozen):
    # The launch environment identifies the exact classpath; verify it before invoking the JVM.
    context = json.loads((main.parent / "run-context.json").read_text())
    env = context["process"]["EnvironmentVariables"]
    for key in ("AOR_SERVER_LIB", "AOR_ARENA_CLASSES"):
        folder = Path(env[key]).resolve()
        if not folder.is_dir() or not any(Path(p).is_relative_to(folder) for p in frozen["inputs"]):
            raise ValueError(f"{key} must point to the frozen main runtime")
    for key in ("AOR_SERVER_LIB", "AOR_ARENA_CLASSES", "AOR_JDK"):
        os.environ[key] = env[key]
    expected_files = [Path(p) for p in frozen["inputs"]]
    if artifact_hashes(expected_files) != frozen["inputs"]:
        raise ValueError("A frozen main-campaign artifact has changed")
    # Reject extra class files or JARs that could change classpath resolution.
    runtime_files = artifact_hashes([Path(env["AOR_SERVER_LIB"]), Path(env["AOR_ARENA_CLASSES"])])
    if any(frozen["inputs"].get(p) != digest for p, digest in runtime_files.items()):
        raise ValueError("The active runtime contains an unregistered file")


async def simulate(db, output, frozen, plan):
    existing = set(db.execute("SELECT idx, config, arm FROM games"))
    keys = ((idx, c, a) for idx in range(plan["tier"]) for c, a in MODES
            if (idx, c, a) not in existing)
    with (output / "arena-stderr.log").open("ab") as log:
        arenas = [Arena(frozen["cmd"], log) for _ in range(plan["workers"])]
        async def worker(arena):
            for idx, c, a in keys:
                req = request(idx, c, a)
                for attempt in range(3):
                    try:
                        result = await arena.game(req)
                        break
                    except (OSError, RuntimeError, ValueError, asyncio.TimeoutError) as exc:
                        print(f"Retry {attempt + 1} at {idx}/{c}/{a}: {exc}", file=sys.stderr)
                        await arena.close()
                        if attempt == 2:
                            raise
                with db:
                    db.execute("INSERT INTO games VALUES(?,?,?,?,?)",
                               (idx, c, a, json.dumps(result, separators=(",", ":")), time.time()))
        tasks = [asyncio.create_task(worker(arena)) for arena in arenas]
        try:
            await asyncio.wait_for(asyncio.gather(*tasks), max(0, plan["deadline"] - time.time()))
        except asyncio.TimeoutError:
            save(db, "deadline_reached", True)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await asyncio.gather(*(arena.close() for arena in arenas))


def contrast(by_cell, cells):
    n = sum(len(by_cell[k]) for k in cells)
    effect = mean(mean(by_cell[k]) for k in cells)
    se = math.sqrt(sum(variance(by_cell[k]) / len(by_cell[k]) for k in cells)) / len(cells)
    delta = NORMAL.inv_cdf(.975) * se
    return {"pairs": n, "estimate_pp": effect, "se_pp": se, "nominal_95_pp": [effect-delta, effect+delta]}


def analyze(db, tier):
    columns = {mode: [None] * tier for mode in MODES}
    changes = dict.fromkeys(MODES, 0)
    for idx, config, arm, raw in db.execute("SELECT idx, config, arm, result FROM games"):
        receipt = json.loads(raw)
        mode = (config, arm)
        if not 0 <= idx < tier or mode not in columns:
            raise ValueError("Receipt lies outside the frozen tier or configuration family")
        if any(receipt.get(k) != v for k, v in request(idx, config, arm).items()):
            raise ValueError("Receipt identity disagrees with its paired design")
        columns[mode][idx] = receipt["winShare"]
        changes[mode] += int(sum(receipt["overrides"].values()) > 0)
    if any(None in values for values in columns.values()):
        raise ValueError("Incomplete tier cannot be analyzed")
    groups = {"standard": [c for c in CELLS if c // 4 % 2 == 0],
              "european": [c for c in CELLS if c // 4 % 2 == 1],
              "ordinary_draw": CELLS[:8], "draw_three": CELLS[8:]}
    groups.update({f"seat_{s+1}": [c for c in CELLS if c % 4 == s] for s in range(4)})
    base = columns[MODES[0]]
    result = {"pairs": tier, "terminal_games": len(MODES)*tier, "baseline_win_share": mean(base),
              "cells": {str(k): tier//16 for k in CELLS}, "comparisons": {}, "across_strengths": {}}
    for config, arm in MODES[1:]:
        scores = columns[config, arm]
        deltas = [100*(v-b) for v,b in zip(scores, base)]
        cells = {c: deltas[c::16] for c in CELLS}
        stats = contrast(cells, CELLS)
        value, se = stats["estimate_pp"], stats["se_pp"]
        radius = NORMAL.inv_cdf(1 - .05/18) * se
        savings = NORMAL.inv_cdf(1 - .05/9) * se
        breakdown = {key: contrast(cells, group) for key, group in groups.items()}
        means = [mean(values) for values in cells.values()]
        count = changes[config, arm]
        stats.update(win_share=mean(scores), family_lower_pp=value-savings,
                     family_two_sided_95_pp=[value-radius, value+radius],
                     meets_practical_target=value-savings > 0 and value >= 1,
                     deals_with_override=count, override_fraction=count/tier,
                     by_group=breakdown, setup_cell_range_pp=[min(means), max(means)])
        result["comparisons"][f"{config}/{arm}"] = stats
    for arm in ARMS:
        rows = [result["comparisons"][f"{config}/{arm}"] for config in CONFIGS]
        estimates = [r["estimate_pp"] for r in rows]
        result["across_strengths"][arm] = {"estimate_range_pp": [min(estimates), max(estimates)],
            "positive_adjusted_count": sum(r["family_lower_pp"] > 0 for r in rows)}
    return result


def execute(db, args):
    with contextlib.closing(read_only(args.main / "campaign.sqlite3")) as main:
        frozen = get(main, "frozen")
        current = timing(main, args.workers, time.time())
    if not current["main_finished"]:
        raise ValueError("Wait for completion of the main study's fixed banks before starting")
    meta = {"main": str(args.main.resolve()), "main_frozen_sha256": source_digest(frozen),
            "workers": args.workers, "inputs": artifact_hashes([HERE/"robustness.py", HERE/"PROTOCOL.md"])}
    if get(db, "identity") not in (None, meta):
        raise ValueError("Robustness inputs, main reference or worker count have changed")
    prepare_environment(args.main, frozen)
    if get(db, "plan") is None:
        with db:
            for key, value in (("identity", meta), ("plan", current)):
                db.execute("INSERT INTO meta VALUES(?,?)",(key,json.dumps(value,sort_keys=True)))
    plan = get(db, "plan")
    if plan["tier"] and time.time() < plan["deadline"] and not get(db, "finished"):
        asyncio.run(simulate(db, args.output, frozen, plan))
    if plan["tier"] and db.execute("SELECT COUNT(*) FROM games").fetchone()[0] == len(MODES)*plan["tier"]:
        summary = analyze(db, plan["tier"])
        path = args.output / "summary.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(summary, indent=2) + "\n")
        tmp.replace(path)
        save(db, "finished", True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "run", "status"])
    parser.add_argument("--main", required=True, type=Path, help="Main campaign output directory")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.action == "plan":
        with contextlib.closing(read_only(args.main / "campaign.sqlite3")) as main_db:
            print(json.dumps(timing(main_db, args.workers, time.time()), indent=2))
        return
    path = args.output / "robustness.sqlite3"
    if args.action == "run":
        args.output.mkdir(parents=True, exist_ok=True)
        with (args.output / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.executescript("""CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
                CREATE TABLE IF NOT EXISTS games(idx INTEGER,config TEXT,arm TEXT,result TEXT,completed REAL,
                PRIMARY KEY(idx,config,arm));""")
                execute(db, args)
    with contextlib.closing(read_only(path)) as db:
        print(json.dumps({"plan": get(db,"plan"), "completed_games":
            db.execute("SELECT COUNT(*) FROM games").fetchone()[0], "finished": bool(get(db,"finished")),
            "deadline_reached": bool(get(db,"deadline_reached"))}, indent=2))


if __name__ == "__main__":
    main()
