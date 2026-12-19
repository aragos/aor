"""Keep the single-setup league supplied and roll over to independent successor banks."""
import argparse
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import campaign as c
from activate import activate, atomic


def evidence_digest(path):
    digest = hashlib.sha256(path.read_bytes())
    probe = path.with_suffix(".probe.json")
    if probe.is_file():
        digest.update(probe.read_bytes())
    return digest.hexdigest()


def inventory(root, cfg):
    used = set(cfg["strategies"])
    for folder in cfg.get("ancestors", []):
        used.update(c.read(Path(folder) / "study.json")["strategies"])
    queue = root / "exploration"
    rejected = queue / "deferred"
    candidates = []
    for directory in (c.HERE / "challengers", queue / "challengers", queue / "scouts", queue / "combinations"):
        for path in sorted(directory.glob("Challenger*.java")):
            if path.stem in used:
                continue
            digest = evidence_digest(path)
            if (rejected / digest).exists():
                continue
            used.add(path.stem)
            candidates.append(path)
    return candidates


def screen(path, parent, cfg):
    # Exercise the candidate in a separate class directory. A broken proposal cannot stall the queue.
    with tempfile.TemporaryDirectory() as tmp:
        classes = Path(tmp)
        command = c.command(parent, cfg)
        cp = command.index("-cp") + 1
        command[cp] = str(classes) + os.pathsep + command[cp]
        subprocess.run([Path(cfg["jdk"]) / "bin/javac", "--release", "21", "-cp", command[cp],
                        "-d", classes, path], check=True, timeout=60)
        deals = [(-715093-seat,seat) for seat in range(4)]
        if path.with_suffix(".probe.json").is_file():
            probe = c.read(path.with_suffix(".probe.json"))
            deals.insert(0,(probe["seed"],probe["seat"]))
        for seed,seat in deals:
            req = c.request(cfg, path.stem, seed, seat, mode="pair", rival="HARD")
            raw = subprocess.check_output(command, input=c.dump(req)+"\n", text=True, timeout=180)
            result = json.loads(raw)
            c.inspect_pair(result)
            if result["first"]:
                return dict(strategy=path.stem, seed=req["game"]["seed"], seat=seat, change=result["first"],
                            digest=result["candidate"]["commandDigest"])
    raise ValueError("No changed decision in four diagnostic deals")


def screen_path(root, cfg, path):
    # Diagnostics are against Hard. Check the evaluator as well as the unmodified source.
    identity = c.dump([cfg["runtime"], cfg["binary"]["HumanArena.class"], path.read_text()])
    return root / "exploration/ready" / hashlib.sha256(identity.encode()).hexdigest()


def ready_queue(root, cfg):
    available = inventory(root, cfg)
    ready = [p for p in available if screen_path(root, cfg, p).is_file()]
    return available, ready


def supply(root):
    directory = root / "exploration"
    (directory / "ready").mkdir(exist_ok=True)
    with (directory / "screen.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while True:
            parent = Path(c.read(root / "paired-worker.json")["home"])
            cfg = c.read(parent / "study.json")
            available, ready = ready_queue(root, cfg)
            if len(available) < 12:
                from combinations import refill
                refill(root, parent, cfg, 12 - len(available))
                available, ready = ready_queue(root, cfg)
            unscreened = [p for p in available if p not in ready]
            if len(ready) >= 16 or not unscreened:
                time.sleep(10)
                continue
            path = unscreened[0]
            identity = screen_path(root, cfg, path)
            try:
                witness = screen(path, parent, cfg)
            except (subprocess.SubprocessError, ValueError) as error:
                deferred = directory / "deferred"
                deferred.mkdir(exist_ok=True)
                digest = evidence_digest(path)
                atomic(deferred / digest, c.dump(dict(idea=path.stem, reason=str(error)[:600])).encode())
            else:
                if screen_path(root, cfg, path) == identity:
                    atomic(identity, c.dump(witness).encode())


def prepare(root, parent, cfg, target):
    _, ready = ready_queue(root, cfg)
    # Make room for an independently scouted lead as well as newly authored mechanisms.
    authored = [p for p in ready if p.parent.name != "scouts"]
    scouted = [p for p in ready if p.parent.name == "scouts"]
    selected = (authored[:3] + scouted[:1] + authored[3:] + scouted[1:])[:4]
    if not selected:
        return False
    # Publish the complete bank and its admission receipts in one rename.
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        scratch = Path(tmp)
        snapshots, evidence = [], []
        for path in selected:
            source = scratch / path.name
            source.write_bytes(path.read_bytes())
            witness = screen_path(root, cfg, source)
            if not witness.exists():
                return False
            snapshots.append(source)
            evidence.append(c.read(witness))
        bank = scratch / "study"
        c.init(bank, SimpleNamespace(previous=parent, paired=root/"paired", release=cfg["release"],
                                     export=None, challenger=snapshots, lanes=10))
        c.save(bank / "screen.json", evidence)
        bank.rename(target)
    return True


def run(root):
    directory = root / "exploration"
    directory.mkdir(exist_ok=True)
    (directory / "challengers").mkdir(exist_ok=True)
    with (directory / "coordinator.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        scout = staging = supplier = None
        next_scout = next_stage = 0
        try:
            while True:
                marker = c.read(root / "paired-worker.json")
                if marker.get("coordinator") != str(Path(__file__).resolve()):
                    return
                home = Path(marker["home"])
                cfg = c.read(home / "study.json")
                if supplier is None or supplier.poll() is not None:
                    supplier = subprocess.Popen([sys.executable,"-B",c.HERE/"explore.py",root,"supply"])
                if (not (directory / "scouts-complete").exists() and time.time() >= next_scout and
                        (scout is None or scout.poll() is not None)):
                    scout = subprocess.Popen([sys.executable,"-B",c.HERE/"remote.py", root])
                    next_scout = time.time() + 60
                if (not (home / "remote.json").exists() and time.time() >= next_stage and
                        (staging is None or staging.poll() is not None)):
                    staging = subprocess.Popen([sys.executable,"-B",c.HERE/"stage.py",home,root/"paired"])
                    next_stage = time.time() + 90
                with closing(c.ledger(home)) as db:
                    bank = c.next_bank(db, home, cfg)
                if bank:
                    # The pinned driver owns this study; a completed bank feeds the next immediately.
                    subprocess.run([sys.executable,"-B",marker["script"],"--home",home,"work","--pairs","512"],check=True)
                    continue
                target = root / f"human-four-{len(cfg.get('ancestors', []))+2:03}"
                if not target.exists() and not prepare(root, home, cfg, target):
                    time.sleep(15)
                    continue
                successor = c.read(target / "study.json")
                if successor["ancestors"][-1] != str(home):
                    raise ValueError("Existing successor belongs to a different predecessor")
                if not (target / "parity.json").exists():
                    c.parity(target, successor)
                # If interrupted between creation and publishing screen evidence, recover a real pair.
                if not (target / "screen.json").exists():
                    c.work(target, successor, 24)
                activate(target, root, Path(marker["scheduler"]))
                next_stage = 0
        finally:
            for child in (scout, staging, supplier):
                if child is not None and child.poll() is None:
                    child.terminate()
                    child.wait()


def health(root, home, cfg, now):
    """Recover a stalled active bank, allowing one restart per half hour."""
    with closing(c.ledger(home)) as db:
        active = c.next_bank(db, home, cfg)
        last = db.execute("SELECT max(finished) FROM results").fetchone()[0] or 0
    activated = c.read(root / "paired-worker.json")["activated"]
    if not active or now - max(last, activated) < 15 * 60:
        return None
    receipt = root / "exploration/last-restart.json"
    if not receipt.exists() or now - c.read(receipt)["time"] >= 30 * 60:
        label = f"gui/{os.getuid()}/dev.aragos.aor.agent-strategy-worker"
        subprocess.run(["launchctl", "kickstart", "-k", label], check=True, timeout=30)
        atomic(receipt, c.dump({"time":now, "study":home.name, "lastResult":last}).encode())
    return "An active bank stopped returning receipts. Inspect the worker log and repair the failing experiment."


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("action",choices=["run","queue","supply","monitor"])
    args = parser.parse_args()
    root = args.root.resolve()
    if args.action == "run":
        run(root)
    elif args.action == "supply":
        supply(root)
    else:
        home = Path(c.read(root / "paired-worker.json")["home"])
        cfg = c.read(home / "study.json")
        all_ideas, ready = ready_queue(root, cfg)
        print(c.dump({"available":[p.stem for p in all_ideas], "ready":[p.stem for p in ready],
                      "blocker":health(root, home, cfg, time.time()) if args.action == "monitor" else None,
                      "authored":sum(p.parent.name == "challengers" for p in all_ideas)}))


if __name__ == "__main__":
    main()
