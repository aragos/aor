"""Install or roll back the paired worker without replacing registered scheduler jobs or their receipts."""

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing

import ongoing

HERE = Path(__file__).resolve().parent
OLD_EMAIL_HOOK = (
    "    from . import paired_bridge\n    paired = paired_bridge.digest(db, at)\n"
    "    if paired is not None:\n        return paired"
)
EMAIL_HOOK = OLD_EMAIL_HOOK.replace("digest(db, at)", "digest(db, at, prose=True)")
PATCHES = {
    "campaign.py": (
        "def work(path, steps):",
        "    from . import paired_bridge\n    if paired_bridge.work(path):\n        return",
    ),
    "reports.py": (
        "def report(db, at, live=False):",
        "    from . import paired_bridge\n    paired = paired_bridge.digest(db, at, live)\n    if paired is not None:\n        return paired",
    ),
    "email_digest.py": (
        "def render(db, at):",
        EMAIL_HOOK,
    ),
    "delivery.py": (
        "def research_instructions(database):",
        "    from . import paired_bridge\n    guidance = paired_bridge.instructions(database)\n    if guidance is not None:\n        return guidance",
    ),
}


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        temporary = f.name
    os.replace(temporary, path)


def update_worker(home):
    # Individual running ticks retain their imported module. The next tick reads the new code.
    # Existing trials keep immutable runtimes, paired seeds, estimator identity and fixed gates.
    app = home / "worker"
    app.mkdir(exist_ok=True)
    with closing(ongoing.connect(home)):
        pass
    for name in ("runtime.py", "OPERATIONS.md", "ongoing.py"):
        atomic(app / name, (HERE / name).read_bytes())
    return app


def update_bridge(home, source):
    """Only replace an adapter previously installed by this command."""
    bridge = source / "paired_bridge.py"
    supplied = (HERE / "paired_bridge.py").read_bytes()
    receipt = home / "previous-worker" / "managed-bridge.sha256"
    if bridge.exists():
        previous = bridge.read_bytes()
        known = (
            receipt.is_file()
            and receipt.read_text().strip() == hashlib.sha256(previous).hexdigest()
        )
        if not known and ast.dump(ast.parse(previous)) != ast.dump(ast.parse(supplied)):
            raise ValueError("Preserve unrecognized changes to the existing reporting bridge")
    atomic(bridge, supplied)
    atomic(receipt, (hashlib.sha256(supplied).hexdigest() + "\n").encode())


def upgrade(home, legacy, database):
    marker = database.parent / "paired-worker.json"
    if not marker.is_file() or Path(json.loads(marker.read_text())["home"]) != home:
        raise ValueError("Specify the currently installed paired worker")
    source = legacy / "scripts/strategy_lab"
    email = source / "email_digest.py"
    text = email.read_text()
    if text.count(OLD_EMAIL_HOOK) == 1:
        updated = text.replace(OLD_EMAIL_HOOK, EMAIL_HOOK)
        compile(updated, str(email), "exec")
    elif text.count(EMAIL_HOOK) == 1:
        updated = None
    else:
        raise ValueError("Preserve unrecognized changes to the existing email hook")
    update_worker(home)
    update_bridge(home, source)
    if updated is not None:
        atomic(email, updated.encode())


def install(home, legacy, database, size):
    if not 1 <= size <= 128:
        raise ValueError("Pairs per scheduler tick must be in 1..128")
    marker = database.parent / "paired-worker.json"
    if marker.exists():
        raise ValueError("The paired worker is already active")
    src = legacy / "scripts/strategy_lab"
    original = home / "previous-worker"
    original.mkdir(exist_ok=True)
    db = sqlite3.connect((home / "research.sqlite3").as_uri() + "?mode=ro", uri=True)
    changed = db.execute(
        "SELECT COUNT(*) FROM pairs WHERE json_type(receipt,'$.first')='object'"
    ).fetchone()[0]
    db.close()
    if not changed:
        raise ValueError("Run a real matched pair with a verified intervention before switching")
    for label in ("worker", "reports", "email"):
        name = "dev.aragos.aor.agent-strategy-" + label
        installed = Path.home() / "Library/LaunchAgents" / (name + ".plist")
        shutil.copy2(installed, original / installed.name)
        status = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{name}"],
            capture_output=True,
            text=True,
            check=True,
        )
        (original / (name + ".status")).write_text(status.stdout)
    paths = {}
    for name, (line, addition) in PATCHES.items():
        path = src / name
        data = path.read_text()
        if data.count(line + "\n") != 1:
            raise ValueError("Unexpected strategy-lab revision in " + name)
        old = original / name
        if not old.exists():
            shutil.copy2(path, old)
        base = old.read_text()
        mod = base.replace(line + "\n", line + "\n" + addition + "\n")
        recognized = (base, mod)
        if name == "email_digest.py":
            recognized += (mod.replace(EMAIL_HOOK, OLD_EMAIL_HOOK),)
        if data not in recognized:
            raise ValueError("Preserve unrecognized local modifications in " + str(path))
        compile(mod, str(path), "exec")
        paths[path] = mod.encode()
    handoff = database.parent / "HANDOFF.md"
    if not (original / "HANDOFF.md").exists():
        shutil.copy2(handoff, original / "HANDOFF.md")
    app = update_worker(home)
    update_bridge(home, src)
    for path, data in paths.items():
        atomic(path, data)
    state = dict(
        script=str(app / "ongoing.py"), home=str(home), activated=time.time(), pairsPerTick=size
    )
    # All old entry points continue to function until this marker is atomically installed.
    handoff_text = (
        f"# Ongoing AoR strategy research\n\nThe existing scheduled worker now executes matched, "
        f"seat-private full-game comparisons. The paired ledger and inbox are at {home}. Read "
        f"{app/'OPERATIONS.md'} for reporting, proposal and qualification commands. Run "
        f"`python3 -B {app/'ongoing.py'} --home {home} report` for closed evidence and progress. "
        f"The legacy study and its historical evidence remain at {database} in {legacy}. "
        f"The same reporting and email jobs continue with their previous schedules and receipts. "
        f"Earlier handoff and saved launch configurations are in {original}.\n"
    )
    atomic(handoff, handoff_text.encode())
    atomic(marker, json.dumps(state, indent=2).encode())
    print(f"Activated {marker}. Existing scheduler labels and outbox are preserved.")


def rollback(home, legacy, db):
    marker = db.parent / "paired-worker.json"
    if not marker.exists():
        raise ValueError("There is no active paired worker marker")
    previous = home / "previous-worker"
    # Removing the pointer restores the old paths immediately. Keep both ledgers and all queued evidence.
    marker.replace(previous / ("paired-worker-retired-" + str(time.time_ns()) + ".json"))
    atomic(db.parent / "HANDOFF.md", (previous / "HANDOFF.md").read_bytes())
    print("Legacy worker restored for subsequent ticks. Paired data retained at " + str(home))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "upgrade", "rollback"])
    for opt in ("home", "legacy", "database"):
        parser.add_argument("--" + opt, type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=16)
    a = parser.parse_args()
    paths = [p.resolve() for p in (a.home, a.legacy, a.database)]
    if a.action == "install":
        install(*paths, a.pairs)
    elif a.action == "upgrade":
        upgrade(*paths)
    else:
        rollback(*paths)
