"""Adapter for an existing strategy-lab scheduler, enabled by one local cutover marker."""

import json
from pathlib import Path
import subprocess
import sys
from datetime import timezone

from . import reports


def marker(database):
    path = Path(database).resolve().parent / "paired-worker.json"
    return json.loads(path.read_text()) if path.exists() else None


def prepare_queue(state, *, inventory_only=False):
    result = subprocess.check_output([sys.executable, "-B", state["script"], "--home", state["home"],
                                      "prepare-queue", *(["--inventory-only"] if inventory_only else [])], text=True)
    return json.loads(result)


def work(database):
    state = marker(database)
    if state is None:
        return False
    subprocess.run(
        [
            "/usr/bin/nice",
            "-n",
            "8",
            sys.executable,
            "-B",
            state["script"],
            "--home",
            state["home"],
            "work",
            "--pairs",
            str(state["pairsPerTick"]),
        ],
        check=True,
    )
    return True


def digest(db, at, live=False, *, prose=False):
    path = db.execute("PRAGMA database_list").fetchone()[2]
    state = marker(path)
    if not state:
        return None
    end = (at if live else reports.window(at)[1]).astimezone(timezone.utc).timestamp()
    if end < state["activated"]:
        return None
    readout = subprocess.check_output(
        [
            sys.executable,
            "-B",
            state["script"],
            "--home",
            state["home"],
            "report",
            "--before",
            str(end),
            *(["--prose"] if prose else []),
        ],
        text=True,
    ).strip()
    if prose:
        return readout
    return (
        "Age of Renaissance paired strategy research\n\n"
        + readout
        + "\n\nIndependent replication advances a candidate to formal qualification against released Hard. "
        "The qualification decision and production verification govern promotion."
    )


def instructions(database):
    state = marker(database)
    if not state:
        return None
    return (
        f"The ongoing paired strategy campaign is in {state['home']}. Read the HANDOFF.md beside "
        f"{database} and its queue instructions. Inspect closed results, the earlier strategy notebook and "
        "user feedback. When the worker reports awaiting-current-runtime, verify the deployed revision, "
        "build and attest that revision's automation runtime and register it as documented in OPERATIONS.md. "
        "Propose an executable, previously untested rule with a concrete cash, card or "
        "market mechanism. Submit it with a distinct rationale to the inbox; when current primitives cannot "
        "express a novel strategy, implement and smoke a new bounded candidate family on a feature branch. "
        "Prefer a mechanism and setup that have never run. A new release alone cannot reopen old discoveries. "
        "For a credible changed interaction, cite a replay or rules diff and use request-retest against the live runtime. "
        "Keep the qualifier informed of new leads. A positive discovery or ordinary replication alone is a "
        "lead. Claim its independent qualification with the frozen study manifest or resume the "
        "qualifying lead's existing ledger. Use Callisto's shared leased workers and the local fallback "
        "as documented for formal qualification. Promote a candidate only after independent formal qualification on the exact released rules, "
        "counts and variants, production parity, saved-game continuity, the project's normal PR/main CI and "
        "Render release gates. The owner authorized pushing the qualified candidate branch to "
        "github.com/aragos/aor, opening and merging its PR after required checks, and fast-forwarding "
        "release to the verified exact main commit. Confirm Render live, API health and web entry "
        "before recording released. Stage the parity-tested research adapter for the promoted Hard "
        "version in the release watcher configuration and verify fresh pairs on that revision. "
        "Resume an existing PR and any pending deployment on retry. "
        "Build a batch of distinct executable candidates from seat play while comparisons run. "
        "Use prepare-queue to import and prescreen them, then check which proposals are ready. "
        "This checkpoint and email sender retain the existing recipients and schedules."
    )
