"""Confirm and qualify the locked three- and five-player expansion transfers on fresh deals."""

import argparse
import fcntl
import sys
from pathlib import Path
from types import SimpleNamespace

import campaign
from scores import review


def evaluate(run, count, spec, final):
    root = run.root
    path = root / "comparisons" / f"{count}-{'sealed' if final else 'confirm'}-{spec['control']}.json"
    if path.exists():
        return campaign.load(path)
    # The common bank adds 10,000 to a production repetition. The protocol stores actual numbers.
    rows = run.bank(
        count, "transfer-final" if final else "transfer-confirm", spec["first"] - 10_000,
        spec["repeats"], spec["control"], run.plan["profile"], "market", final=final,
    )
    result = review(rows, versus_shipped=spec["control"] == "shipped")
    campaign.save(path, result)
    print(count, path.name, result["overall"], "qualified", result["qualified"], flush=True)
    return result


def complete_count(run, count, accepted, reason, parity=None):
    policy = run.plan["profile"] if accepted else "market"
    campaign.save(run.root / "final" / f"{count}.json", dict(
        qualified=accepted, reason=reason, browser=parity, checkpoint=run.export(count, policy),
    ))


def run_transfer(root):
    args = SimpleNamespace(
        output=root, action="run", callisto="aragos@192.168.86.44",
        remote_base="/home/aragos/aor-worker/current-rules-leagues",
        reference_bundle=None,
    )
    with (root / "coordinator.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (root / "completed.json").exists():
            return
        if not (root / "bundle/manifest.json").is_file():
            raise ValueError("Prepare the transfer bundle before starting the run.")
        if Path(__file__).resolve() != root / "bundle/transfer.py":
            raise ValueError("Run the immutable copy of transfer.py under the bundle.")
        digest = campaign.prepare(args)
        run = campaign.Campaign(args, digest)
        run.plan = campaign.load(root / "bundle/transfer-plan.json")
        args.deadline_hours = run.plan["deadlineHours"]
        campaign.GAME_LIMIT = campaign.DISCOVERY_LIMIT = run.plan["maxGames"]
        counts = run.plan["counts"]
        # Record both confirmations before the more expensive sealed comparisons.
        for count in counts:
            if (root / "final" / f"{count}.json").exists():
                continue
            confirmation = evaluate(run, count, run.plan["confirmation"], final=False)
            if not confirmation["qualified"]:
                complete_count(run, count, False, "Confirmation failed")
        for count in counts:
            if (root / "final" / f"{count}.json").exists():
                continue
            for spec in run.plan["sealed"]:
                if not evaluate(run, count, spec, final=True)["qualified"]:
                    complete_count(run, count, False, f"Sealed comparison failed against {spec['control']}")
                    break
            else:
                asset = run.export(count, run.plan["profile"], prefix="finalist-")
                parity = run.browser(count, asset)
                accepted = asset["bytes"] <= 150_000 and parity["withinBudget"]
                complete_count(run, count, accepted, "Passed" if accepted else "Export gate failed", parity)
        campaign.save(root / "completed.json", {
            "state": run.state, "qualified": {
                str(count): campaign.load(root / "final" / f"{count}.json")["qualified"]
                for count in counts
            },
        })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    root = parser.parse_args().output.resolve()
    try:
        run_transfer(root)
    except campaign.BudgetExpired:
        campaign.save(root / "stopped.json", {"reason": "Charged game limit or deadline reached"})
    except campaign.ShardUnavailable as error:
        campaign.save(root / "stopped.json", {"reason": str(error)})
        print(str(error), file=sys.stderr)
