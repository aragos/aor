"""Route the registered worker and reporting bridge to a verified single-setup study."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time

from campaign import HERE, previous_series, read, verify

sys.path.insert(0, str(HERE.parent / "ongoing"))
from cutover import atomic, update_bridge


def install_reporting(notebook, scheduler):
    package = scheduler / "scripts/strategy_lab"
    update_bridge(notebook / "paired", package)
    path = package / "checkpoints.py"
    source = path.read_text()
    hook = "    if paired_bridge.refill(path, db, thread, now, private_checkpoint):\n        return\n"
    if hook not in source:
        anchor = "    marker = paired_bridge.marker(path)\n"
        if source.count(anchor) != 1:
            raise ValueError("Could not identify the scheduler follow-up entry point")
        updated = source.replace(anchor, hook + anchor)
        compile(updated, str(path), "exec")
        atomic(path, updated.encode())


def activate(home, notebook, scheduler):
    cfg = read(home / "study.json")
    verify(home, cfg)
    with closing(sqlite3.connect((home / "results.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT 1 FROM results WHERE phase='discovery' AND json_type(receipt,'$.first.selected')='text'").fetchone()
        if not row and not (home / "screen.json").is_file():
            raise ValueError("Run a terminal pair with an actual changed action before cutover")
    marker = notebook / "paired-worker.json"
    old = read(marker)
    if old["home"] == str(home):
        return
    if old.get("study") == "human-four":
        ancestors = cfg.get("ancestors", [])
        if not ancestors or ancestors[-1] != old["home"]:
            raise ValueError("Prepare a successor against the active series and its retained league")
        _, opponents = previous_series(Path(old["home"]))
        if cfg.get("opponents") != opponents:
            raise ValueError("The successor must face the active series' retained opponents")
    backup = home / "previous"
    backup.mkdir(exist_ok=True)
    handoff = notebook / "HANDOFF.md"
    for path in (handoff, marker):
        if not (backup / path.name).exists():
            shutil.copy2(path, backup / path.name)
    install_reporting(notebook, scheduler)
    # Pin both the Python driver and the executable classes. Edits to the development
    # checkout cannot silently change a running comparison or its source of verification.
    runner = home / "worker"
    runner.mkdir(exist_ok=True)
    for name in ("campaign.py", "summary.py", "OPERATIONS.md"):
        shutil.copy2(HERE / name, (runner if name.endswith(".py") else home) / name)
    for name in ("runtime.py", "paired_compute.py"):
        shutil.copy2(HERE.parent / "ongoing" / name, runner / name)
    shutil.copy2(HERE.parent / "callisto/pool.py", runner / "pool.py")
    atomic(home / "capacity.json", json.dumps({"local": min(10, os.cpu_count() or 10)}).encode())
    active = dict(study="human-four", home=str(home), script=str(runner / "campaign.py"),
                  activated=time.time(), pairsPerTick=512, previousFile=str(backup / marker.name),
                  coordinator=str(HERE / "explore.py"), scheduler=str(scheduler))
    atomic(handoff, (f"# Four-player human strategy campaign\n\n"
                     f"The worker, research checkpoint and reports use {home}. "
                     f"Read {home/'OPERATIONS.md'}. Campaign sources are in {HERE}. "
                     f"The previous ledger and its active comparison "
                     f"are retained in {old['home']}. The coordinator automatically selects the next batch.\n").encode())
    atomic(marker, json.dumps(active, indent=2).encode())


if __name__ == "__main__":
    os.umask(0o077)
    arg = argparse.ArgumentParser(description=__doc__)
    for key in ("home", "notebook", "scheduler"):
        arg.add_argument("--" + key, type=Path, required=True)
    args = arg.parse_args()
    activate(args.home.resolve(), args.notebook.resolve(), args.scheduler.resolve())
