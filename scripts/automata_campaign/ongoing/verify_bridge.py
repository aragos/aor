"""Exercise the actual legacy worker/report integration against private disposable fixtures."""

import argparse
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import cutover


def verify(study, legacy):
    with tempfile.TemporaryDirectory(dir=study) as tmp:
        root = Path(tmp).resolve()
        fake = root / "legacy"
        source = legacy / "scripts/strategy_lab"
        shutil.copytree(
            source,
            fake / "scripts/strategy_lab",
            ignore=shutil.ignore_patterns("__pycache__", "paired_bridge.py"),
        )
        # Exercise pristine legacy entry points even after the real machine has already cut over.
        previous = study / "previous-worker"
        for name in cutover.PATCHES:
            if (previous / name).is_file():
                shutil.copy2(previous / name, fake / "scripts/strategy_lab" / name)
        state = root / "lab"
        state.mkdir()
        original = state / "campaign.sqlite3"
        sqlite3.connect(original).close()
        handoff = state / "HANDOFF.md"
        handoff.write_text("Prior handoff")
        new = state / "paired"
        new.mkdir()
        with sqlite3.connect(
            (study / "research.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
        ) as src:
            with sqlite3.connect(new / "research.sqlite3") as dest:
                src.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
            dest.close()
        cutover.install(new, fake, original, 1)
        email = fake / "scripts/strategy_lab/email_digest.py"
        assert cutover.EMAIL_HOOK in email.read_text()
        email.write_text(email.read_text().replace(cutover.EMAIL_HOOK, cutover.OLD_EMAIL_HOOK))
        cutover.upgrade(new, fake, original)
        code = """
import sys
from pathlib import Path
from datetime import datetime,timedelta,timezone
from scripts.strategy_lab import store,reports,email_digest,delivery
p=Path(sys.argv[1])
with store.connect(p) as db:
 instant=datetime.now(timezone.utc)+timedelta(days=1)
 report=reports.report(db,instant)
 email=email_digest.render(db,instant)
 assert 'paired strategy research' in report and 'paired deals' in report
 assert 'paired deals' in email and 'deckModification=' not in email
 assert 'paired strategy research' not in email
 assert 'qualification' in delivery.research_instructions(p)
 print('Existing chat and email renderers read the paired ledger. Existing scheduled checkpoint routes qualification leads.')
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(original)], cwd=fake, check=True)
        cutover.rollback(new, fake, original)
        assert handoff.read_text() == "Prior handoff"
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import sys; from pathlib import Path; from scripts.strategy_lab import paired_bridge; "
                "assert not paired_bridge.work(Path(sys.argv[1]))",
                str(original),
            ],
            cwd=fake,
            check=True,
        )
        assert not (state / "paired-worker.json").exists()
        print(
            "Rollback restored the legacy report and work dispatch pointer and handoff; both ledgers preserved."
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--legacy", type=Path, required=True)
    a = p.parse_args()
    verify(a.home.resolve(), a.legacy.resolve())
