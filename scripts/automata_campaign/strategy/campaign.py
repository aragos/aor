"""Run only inside an immutable strategy campaign created by freeze.py."""
import argparse
import asyncio
from contextlib import closing
import fcntl
import os
from pathlib import Path
import plistlib
import sqlite3

import design
import diagnosis
import evidence
import ledger
import pilot
import program
import runner


def identity(root, hosts):
    remote = root / "remote.json"
    return dict(manifest=pilot.digest(root / "manifest.json"),
                machines=[name for name, _ in hosts],
                host=pilot.read(remote)["host"] if remote.exists() else None)


def launch_agent(root, args, manifest):
    """Write an uninstalled login job. Loading the job is a separate launch decision."""
    spec = dict(Label=f"dev.aragos.aor.strategy-{manifest[:16]}", RunAtLoad=True,
                WorkingDirectory=str(root), ProcessType="Standard", ThrottleInterval=120,
                KeepAlive={"SuccessfulExit": False},
                ProgramArguments=["/usr/bin/python3", "-B", str(root / "runtime/campaign.py"),
                                  "run", "--local", str(args.local), "--remote", str(args.remote)],
                StandardOutPath=str(root / "worker.log"),
                StandardErrorPath=str(root / "worker.err.log"))
    path = root / (spec["Label"] + ".plist")
    runner.atomic_text(path, plistlib.dumps(spec).decode())
    print(path)


def fixtures(root, config):
    """Cover each Hard route with every opponent lineup, outside the experiment."""
    model = pilot.read(root / "runtime/purchase-v1.json")
    for cell in config["fixtureCells"]:
        challenger = design.routed(config["controller"], cell, config)
        arms = dict(hard=design.HARD, candidate=challenger)
        for position, roster in enumerate(design.ROSTERS):
            row = config["cells"][cell]
            yield dict(row, seat=position % row["count"], cell=cell,
                       seed=config["verification"][cell], trace=False,
                       model=model, roster=roster, arms=arms, opponent=challenger)


async def verify(root, config, hosts):
    async def check(host, command):
        worker = pilot.Worker(host, command, design.validate)
        traces = []
        try:
            for job in fixtures(root, config):
                result = await asyncio.wait_for(worker.play(job), 300)
                for arm in result["arms"].values():
                    del arm["nanos"], arm["maxNanos"]
                result.pop("cpuNanos", None)
                traces.append(design.fingerprint(result))
        finally:
            await worker.close()
        return traces

    results = await asyncio.gather(*(check(*h) for h in hosts))
    if any(item != results[0] for item in results[1:]):
        raise ValueError("Worker hosts disagree on synthetic choices or measurements")
    pilot.save(root / "verified.json", dict(identity(root, hosts), checks=results[0]))
    print(f"Verified {len(results[0])} matched fixtures per host on {len(hosts)} host(s)")


def publish(run, final):
    """Publish only the fresh comparison, retaining the original independent test decisions."""
    root = run.root
    pilot.save(root / "evaluation.json", final)
    for name, summary in final["diagnoses"].items():
        runner.atomic_text(run.results / f"{name}.md", diagnosis.report(name, summary))
    # Skip the unmodified report renderer’s development section. This run never trains.
    rendered = evidence.report(dict(winners={}, counts={}), final)
    intro, _ = rendered.split("## Purchase checkpoint", 1)
    _, results = rendered.split("## Independent evaluation", 1)
    text = (intro + f"Frozen candidate `{run.config['digest']}` against Hard on "
            f"`{run.config['release']}`, including the event rebuild bonus.\n\n"
            "## Independent evaluation" + results)
    if final["qualified"]:
        proposal = pilot.read(root / "candidate.json")
        selected = pilot.read(root / "selection.json")["eligible"]
        routes = {str(cell): run.config["cells"][cell] for cell in selected
                  if run.config["cells"][cell]["count"] in final["qualified"]}
        review = dict(proposal, status="offline review only", routes=routes,
                      qualified=final["qualified"], transfer=final["transfer"],
                      release=run.config["release"], evidence=design.fingerprint(final),
                      fallback="recorded Hard for this setup")
        pilot.save(root / "review.json", review)
        text += "\nReview the controller and routes in [review.json](review.json).\n"
    runner.atomic_text(root / "report.md", text)


async def supervise(run):
    try:
        final = await program.qualify(run, run.config["controller"])
        run.check()
        publish(run, final)
        run.status("complete", reason="Independent qualification complete.")
        (run.root / "finished").touch()
    except runner.Paused:
        run.status("paused")
    except (ledger.Stop, ValueError, KeyError, TypeError, sqlite3.IntegrityError) as error:
        run.status("incomplete", reason=str(error))
        (run.root / "stopped").touch()
        raise
    finally:
        await run.close()


def execute(root, args):
    config = pilot.check(root)
    if pilot.digest(root / "parity.json") != config["parity"]:
        raise ValueError("Incumbent parity evidence changed")
    if os.getenv("AOR_PURCHASE_POLICY", "true") != "true":
        raise ValueError("Qualification requires the default December purchase controller")
    hosts = list(pilot.commands(root, config, "StrategyArena"))
    if args.action == "verify":
        asyncio.run(verify(root, config, hosts))
        return
    receipt = pilot.read(root / "verified.json")
    if any(receipt[k] != value for k, value in identity(root, hosts).items()):
        raise ValueError("Verify the current manifest and worker hosts before dispatch")
    if args.action == "agent":
        launch_agent(root, args, receipt["manifest"])
        return
    with closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        limits = {k: design.LIMITS[k] for k in ("qualification", "retry")}
        book = ledger.Ledger(db, receipt["manifest"], limits, design.DURATION)
        workers = [pilot.Worker(host, command, design.validate) for host, command in hosts
                   for _ in range(args.local if host == "local" else args.remote)]
        asyncio.run(supervise(runner.Campaign(root, config, book, workers)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify", "run", "agent", "status"])
    parser.add_argument("--local", type=int, default=1, choices=range(1, 9))
    parser.add_argument("--remote", type=int, default=10, choices=range(11))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    os.umask(0o077)
    if args.action == "status":
        print((root / "status.json").read_text())
        return
    if not (root / "manifest.json").is_file() or (root / "runtime/campaign.py") != Path(__file__).resolve():
        parser.error("Use the packaged runtime in a frozen campaign directory")
    with (root / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "run" and any((root / f).exists() for f in ("pause", "stopped", "finished")):
            return
        execute(root, args)


if __name__ == "__main__":
    main()
