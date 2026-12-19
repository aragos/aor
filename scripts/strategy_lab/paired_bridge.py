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
    if state.get("coordinator"):
        subprocess.run(["/usr/bin/nice", "-n", "8", sys.executable, "-B", state["coordinator"],
                        str(Path(database).resolve().parent), "run"], check=True)
        return True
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
    human_renderer = state.get("script") if state.get("coordinator") else None
    while end < state["activated"]:
        state = (json.loads(Path(state["previousFile"]).read_text()) if "previousFile" in state
                 else state.get("previous"))
        if not state:
            return None
    readout = subprocess.check_output(
        [
            sys.executable,
            "-B",
            (human_renderer if human_renderer and state.get("study") == "human-four" else state["script"]),
            "--home",
            state["home"],
            "report",
            "--before",
            str(end),
            *(["--prose"] if prose else []),
        ],
        text=True,
    ).strip()
    if prose or state.get("study") == "human-four":
        return readout
    return (
        "Age of Renaissance paired strategy research\n\n"
        + readout
        + "\n\nIndependent replication advances a candidate to formal qualification against released Hard. "
        "The qualification decision and production verification govern promotion."
    )


def refill(database, db, thread, now, checkpoint):
    """The existing private investigator authors strategies while the game workers run."""
    state = marker(database)
    if not state or not state.get("coordinator"):
        return False
    root = Path(database).resolve().parent
    raw = subprocess.check_output([sys.executable, "-B", state["coordinator"], str(root), "monitor"], text=True)
    queue = json.loads(raw)
    if queue["authored"] < 14 or queue.get("blocker"):
        # Key by hour and study, so a rapidly consumed batch can replenish again after rollover.
        slot = "campaign-ideas-" + Path(state["home"]).name + "-" + now.strftime("%Y-%m-%dT%HZ")
        message = (
            f"Maintain 24 distinct playable ideas for the fixed four-player European campaign. "
            f"There are {queue['authored']} unused authored proposals. Write new self-contained "
            f"ChallengerName.java policies into {root/'exploration/challengers'}. "
            "Use the campaign's feature checkout from HANDOFF.md and ChallengerPolicy interface. "
            "Use completed self-play and development replays to identify distinct mechanisms or responses "
            "to successful strategies: bids, risk, attack targets, card timing, trade portfolios and "
            "advance sequencing. Check active and previous rosters and ready/deferred candidates. "
            "Each class must state the idea in one short plain-English Javadoc sentence, use only seat-visible "
            "facts and legal candidates, and depend only on the frozen arena. Compile before publishing each "
            "source via atomic rename. The coordinator screens and starts batches automatically. "
            "Leave the reserved games to the evaluator and keep external reports on their existing schedule."
        )
        if queue.get("blocker"):
            message = queue["blocker"] + " Resume the same saved seeds. " + message
        checkpoint(db, database, "private-human-strategy-refill:" + thread, slot, message, guidance=message)
    return True


def instructions(database):
    state = marker(database)
    if not state:
        return None
    if state.get("study") == "human-four":
        return (
            f"The single-setup campaign is in {state['home']}. Read its OPERATIONS.md and run "
            f"the worker's report. Use development replays and closed paired outcomes to propose "
            "one new mechanism at a time on this same setup. Retain verified historical opponents. "
            "The continuous coordinator handles successor creation, verified compute, parity and cutover. "
            "Place new self-contained ChallengerName.java policies in the documented challenger queue. "
            "Keep the user report brief: what has improved, what failed and what is being tried next. "
            "Keep move traces, filenames, threshold grids and receipts in the private ledger. "
            "Review held-out decisions only after selecting the finalist. Fresh playtests require "
            "an actual participant. Report results through the existing schedule."
        )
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
