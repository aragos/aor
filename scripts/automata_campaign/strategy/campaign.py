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
import progress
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
    games = pilot.read(root / "runtime/routed.json")
    if len(games) != 7 or len(config["reference"]) != 7:
        raise ValueError("The seven hosted routes need independent reference games")
    model = pilot.read(root / "runtime/purchase-v1.json")
    for fixture, previous in zip(games, config["reference"]):
        arms = dict(hard=design.HARD, learner=design.LEARNER, combined=design.COMBINED)
        yield dict(fixture["request"], roster="incumbent", model=model, trace=False, arms=arms), previous
    four = next(g["request"] for g in games if g["request"]["count"] == 4)
    base = dict(four, model=model, trace=False, roster="incumbent")
    three = next(g["request"] for g in games if g["request"]["count"] == 3)
    six = next(g["request"] for g in games if g["request"]["count"] == 6)
    danger = dict(six, model=model, trace=False, roster="incumbent")
    # Reserved regression deals include a six-seat avoidable self-hit and an ordinary
    # three-seat leader with a usable discount. A missed opportunity cannot verify routing.
    examples = {"black-death": dict(danger, seed=92020),
                "leader": dict(three, seed=92017, model=model, trace=False, roster="incumbent")}
    for key in design.FAMILIES:
        yield dict(examples.get(key, base), arms={"base": design.HARD},
                   sample=dict(family=key, skip=0, salt=37)), {}
    policies = {"black-death": dict(weights={"ownLoss": -1., "rivalMarkers": 1.}, threshold=0.),
                "leader": dict(weights={"unfundedCredit": -1., "protection": -1.}, threshold=0.)}
    yield dict(examples["black-death"], arms=dict(hard=design.HARD,
               cards=dict(design.HARD, policies=policies))), {}
    for focus in ("late", "danger", "economy"):
        yield dict(danger, arms={"base": design.HARD},
                   sample=dict(family="purchase", focus=focus, skip=0, salt=37)), {}
    trial = dict(weights={"survival.headroom": .01, "economy.indulgenceSwing": .002},
                 threshold=0.)
    yield dict(danger, arms=dict(guarded=dict(design.HARD, purchase="guarded"),
                                 adaptive=dict(design.HARD, purchase="adaptive"),
                                 fitted=dict(design.HARD, policies={"purchase": trial}))), {}
    for roster in ("mixed", "adopting", "pressure", "counter"):
        controls = {k: dict(design.HARD, purchase=k) for k in ("short", "locked", "basket", "rule")}
        yield dict(base, arms=controls, roster=roster, opponent=design.COMBINED), {}


async def verify(root, config, hosts):
    async def check(host, command):
        worker = pilot.Worker(host, command, design.validate)
        traces = []
        try:
            for job, previous in fixtures(root, config):
                result = await asyncio.wait_for(worker.play(job), 300)
                arms = result["arms"]
                family = job.get("sample", {}).get("family")
                if family in ("black-death", "leader"):
                    signal = "avoidableSelfHarm" if family == "black-death" else "affordableSaving"
                    sample = result["sample"]
                    if not sample or sample["baseline"].get(signal, 0) <= 0:
                        raise ValueError(f"{host} missed the {family} intervention fixture")
                if "cards" in arms and not arms["cards"]["switches"]:
                    raise ValueError(f"{host} failed to apply card policies")
                for key, reference in previous.items():
                    if key == "plan":
                        continue
                    if any(arms[key][k] != reference[k] for k in ("win", "digest", "discussion")):
                        raise ValueError(f"{host} failed {key} parity at seed {job['seed']}")
                for arm in arms.values():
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


def publish(run, outcome):
    """Only generate an offline review proposal after independent validation."""
    root = run.root
    final = outcome["final"]
    checkpoint = run.db.summary("replication")
    if run.config["smoke"]:
        text = "# Infrastructure rehearsal\n\n" + outcome["reason"] + "\n"
    else:
        text = evidence.report(checkpoint, final or {"counts": {}})
        text += "\n" + outcome["reason"] + "\n"
    text += "\nSee [development](development.md) and [automatic diagnostics](diagnosis.md).\n"
    if final:
        pilot.save(root / "evaluation.json", final)
        for name, summary in final["diagnoses"].items():
            runner.atomic_text(run.results / f"{name}.md", diagnosis.report(name, summary))
    runner.atomic_text(root / "diagnosis.md", progress.diagnostics(run.db, final, smoke=run.config["smoke"]))
    if final and final["qualified"]:
        proposal = pilot.read(root / "candidate.json")
        selected = pilot.read(root / "selection.json")["eligible"]
        routes = {str(cell): run.config["cells"][cell] for cell in selected
                  if run.config["cells"][cell]["count"] in final["qualified"]}
        review = dict(proposal, status="offline review only", routes=routes,
                      pilotWeights=run.model, priorEligible=run.config["priorEligible"],
                      qualified=final["qualified"], transfer=final["transfer"],
                      release=run.config["release"], evidence=design.fingerprint(final),
                      fallback="recorded Hard for this setup")
        pilot.save(root / "review.json", review)
        text += ("\nReview the frozen controller and routes in [review.json](review.json). "
                 "Browser integration, latency, privacy, saved-game compatibility and a "
                 "release decision are still required.\n")
    runner.atomic_text(root / "report.md", text)


async def supervise(run):
    try:
        outcome = await program.execute(run)
        run.check()
        publish(run, outcome)
        run.status("complete", reason=outcome["reason"])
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
    hosts = list(pilot.commands(root, config, "StrategyArena"))
    if args.action == "verify":
        asyncio.run(verify(root, config, hosts))
        return
    receipt = pilot.read(root / "verified.json")
    if any(receipt[k] != value for k, value in identity(root, hosts).items()):
        raise ValueError("Verify the current manifest and worker hosts before dispatch")
    if config["smoke"] and (args.local > 2 or len(hosts) > 1):
        raise ValueError("Rehearsal is local only with at most two workers")
    if args.action == "agent":
        launch_agent(root, args, receipt["manifest"])
        return
    with closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        book = ledger.Ledger(db, receipt["manifest"], design.LIMITS, design.DURATION)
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
