"""Resume the frozen transfer study. Verification fixtures never enter the deal ledger."""
import argparse
import asyncio
from contextlib import closing
import fcntl
import os
from pathlib import Path
import sqlite3

if __package__:
    from . import pilot, qualification, study_design as design
else:
    import pilot
    import qualification
    import study_design as design


def deterministic(receipt):
    """Timing observations vary between hosts. Every gameplay observation must match."""
    return {name: {key: value for key, value in arm.items()
                   if key not in ("nanos", "maxNanos")}
            for name, arm in receipt["arms"].items()}


def fixtures(root, model):
    reference = pilot.read(root / "runtime/routed.json")
    versions = set()
    for i, fixture in enumerate(reference):
        req = fixture["request"]
        signature = (req["count"], tuple(req["adopters"]), req.get("cardSurplus", False))
        versions.add(signature)
        stage = "planning" if req["count"] == 4 else "risk"
        yield dict(req, stage=stage, roster="incumbent", model=model, trace=False), fixture
    if len(versions) != 7:
        raise ValueError("Verification requires all seven hosted controllers")
    # Rehearse every final lineup on a known deal outside the scientific banks.
    four = next(r["request"] for r in reference if r["request"]["count"] == 4)
    for roster in design.ROSTERS[1:]:
        yield dict(four, stage="final", roster=roster, model=model, trace=False), None


async def verify(root, config, hosts, model):
    async def matches(name, command):
        worker = pilot.Worker(name, command, design.validate)
        results = []
        try:
            for req, fixture in fixtures(root, model):
                receipt = await asyncio.wait_for(worker.play(req), 240)
                arms = deterministic(receipt)
                if fixture and any(arms["hard"][k] != fixture[k] for k in ("win", "digest", "discussion")):
                    raise ValueError(f"Hosted game mismatch on {name} at seed {req['seed']}")
                results.append(arms)
        finally:
            await worker.close()
        return results

    checks = await asyncio.gather(*(matches(*host) for host in hosts))
    if any(other != checks[0] for other in checks[1:]):
        raise ValueError("Local and remote study outcomes differ")
    if not any(r.get("combined", {}).get("nodes") for r in checks[0]):
        raise ValueError("Verification did not exercise expanded planning")
    pilot.save(root / "verified.json", dict(manifest=pilot.digest(root / "manifest.json"),
               machines=[h for h, _ in hosts], checks=checks[0], audit=config["audit"]))


def write_report(root, stage, rows):
    report = root / f"{stage}.md"
    pending = report.with_suffix(".pending")
    pending.write_text(qualification.report(rows))
    pending.replace(report)


def freeze_final(root, config, ledger):
    """Bind the adaptive mask to complete risk evidence before dispatching any final job."""
    if ledger.pending("risk"):
        raise ValueError("Cannot open the final bank while risk comparisons remain")
    ids = qualification.select(lambda: design.rows(ledger, config, "risk"))
    selected = design.by_count(config["cells"], ids)
    sizes = design.finals(selected)
    selection = dict(manifest=pilot.digest(root / "manifest.json"), eligible=ids, sizes=sizes)
    path = root / "selection.json"
    if path.exists():
        if pilot.read(path) != selection:
            raise ValueError("Selected setups changed after the final bank was locked")
    else:
        if ledger.db.execute("SELECT 1 FROM attempts WHERE stage='final' LIMIT 1").fetchone():
            raise ValueError("Final attempts require the original locked selection")
        pilot.save(path, selection)
    config["selected"] = selected
    ledger.plan["final"] = sizes


async def run(root, config, ledger, workers, model):
    config["all"] = design.by_count(config["cells"], range(len(config["cells"])))

    def rows():
        return design.rows(ledger, config)

    try:
        for stage in ("planning", "risk", "final"):
            if stage == "final":
                freeze_final(root, config, ledger)
            while ledger.pending(stage):
                if (root / "pause").exists():
                    pilot.save(root / "status.json", ledger.status("paused"))
                    return
                await pilot.run_bank(root, config, ledger, workers, stage, model, design.job)
            pilot.save(root / "status.json", ledger.status(f"{stage} complete"))
            if stage != "final" and not (root / f"{stage}.md").exists():
                write_report(root, stage, lambda: design.rows(ledger, config, stage))
    finally:
        await asyncio.gather(*(worker.close() for worker in workers))
    write_report(root, "report", rows)
    pilot.save(root / "status.json", ledger.status("complete"))
    (root / "finished").touch()


def execute(root, args):
    config = pilot.check(root)
    model = pilot.read(root / "runtime/purchase-v1.json")
    hosts = list(pilot.commands(root, config, "PurchaseStudy"))
    if args.action == "verify":
        asyncio.run(verify(root, config, hosts, model))
        return
    verified = pilot.read(root / "verified.json")
    manifest = pilot.digest(root / "manifest.json")
    if (verified["manifest"] != manifest or verified["machines"] != [name for name, _ in hosts]):
        raise ValueError("Verify this study and its workers before dispatch")
    with closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        banks = design.first_banks(config["cells"])
        ledger = pilot.Ledger(db, manifest, banks=banks, costs=design.COST, limit=design.LIMIT)
        workers = [pilot.Worker(name, command, design.validate) for name, command in hosts
                   for _ in range(args.local if name == "local" else args.remote)]
        try:
            asyncio.run(run(root, config, ledger, workers, model))
        except (pilot.Stop, ValueError, sqlite3.IntegrityError) as exc:
            pilot.save(root / "status.json", ledger.status(f"Incomplete: {exc}"))
            (root / "stopped").touch()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify", "run", "status"])
    parser.add_argument("--local", type=int, default=8, choices=range(1, 11))
    parser.add_argument("--remote", type=int, default=10, choices=range(11))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    os.umask(0o077)
    if args.action == "status":
        print((root / "status.json").read_text())
        return
    with (root / "study.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "run" and any((root / f).exists() for f in ("finished", "pause", "stopped")):
            return
        execute(root, args)


if __name__ == "__main__":
    main()
