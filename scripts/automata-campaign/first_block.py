"""Reserve the first fresh development screens and confirmations for the 28-day campaign."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import gzip
import json
import math
from pathlib import Path
import subprocess
import sys
from threading import Lock
import time

from campaign import BASE, COUNTS, load, save
from ledger import DAY, Ledger
from readiness import current_release, package, recover, run_worker, stage
from scores import estimate, review

ROSTERS = 2
SHARD_REPEATS = 4


def prepare(root, ledger, bundle):
    """A bank can be reserved before its clock starts. Confirmation deals are never screened."""
    baselines = load(root / "bundle/baselines.json")["counts"]
    four = baselines["4"]["policy"]
    experiments = []
    for count in COUNTS:
        released = baselines[str(count)]["policy"]
        profile = BASE if released == "market" else released
        if profile["expansion"]:
            proposals = {
                "expansion-ablation": dict(profile, expansion=[]),
                "half-expansion": dict(profile, expansion=[weight * .5 for weight in profile["expansion"]]),
            }
        else:
            proposals = {
                "four-player-expansion-transfer": dict(profile, expansion=four["expansion"]),
                "half-four-player-expansion-transfer": dict(
                    profile, expansion=[weight * .5 for weight in four["expansion"]],
                ),
            }
        for family, candidate in proposals.items():
            trial = {
                "name": f"{count}-{family}", "bundle": bundle, "count": count,
                "control": released, "candidate": candidate, "adopter": released,
                "final": False, "pilot": False, "futures": 0,
            }
            banks = {}
            for phase, minimum in (("screen", 512), ("confirm", 4096)):
                specification = dict(trial, phase=phase)
                name = f"week-1-{trial['name']}-{phase}"
                repeats = math.ceil(minimum / (ROSTERS * COUNTS[count]))
                first = ledger.reserve(name, repeats, specification)
                banks[phase] = {"first": first, "repeats": repeats}
            experiments.append(dict(trial, **banks))
    plan = {"bundle": bundle, "experiments": experiments}
    save(root / "first-block.json", plan)
    return plan


def bank(args, ledger, layout, spec, first, repeats, *, week=0):
    shards = [
        dict(spec, first=first + offset, repeats=min(SHARD_REPEATS, repeats - offset))
        for offset in range(0, repeats, SHARD_REPEATS)
    ]

    hosts = ("mac", "callisto")
    slots = {host: Lock() for host in hosts}

    def dispatch(primary, job):
        receipt = recover(args, job, ledger, layout)
        if receipt is not None:
            return receipt
        per_world = 4 if job.get("probe") else 2
        if job.get("diagnose"):
            per_world = 1
        elif job.get("futures"):
            per_world = 4 * job["futures"]
        maximum = len(layout.expected(job)) * per_world
        fallback = hosts[1 - hosts.index(primary)]
        for host in (primary, fallback):
            with slots[host]:
                if time.time() >= job["until"]:
                    raise TimeoutError("The evaluation window closed.")
                attempt = ledger.charge(job, host, maximum, week=week)
                try:
                    receipt = run_worker(args, job, host)
                    games = layout.validate(job, receipt)
                except (OSError, subprocess.SubprocessError, ValueError) as failure:
                    if host == fallback:
                        raise RuntimeError("The paired shard remains pending on both workers.") from failure
                    receipt = recover(args, job, ledger, layout)
                    if receipt is not None:
                        return receipt
                    continue
                return ledger.credit(job, attempt, receipt, games)
        raise AssertionError("A shard dispatch requires two configured workers.")

    def rows(primary, job):
        return json.loads(gzip.decompress(dispatch(primary, job)))["rows"]

    if len(shards) == 1:
        return rows("mac", shards[0])

    pending = iter(enumerate(shards[2:], start=2))
    queue_lock = Lock()

    def on_host(host, first_index):
        completed = [(first_index, rows(host, shards[first_index]))]
        while True:
            with queue_lock:
                item = next(pending, None)
            if item is None:
                return completed
            index, job = item
            completed.append((index, rows(host, job)))

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(on_host, host, index) for index, host in enumerate(hosts)]
        completed = sorted(item for task in tasks for item in task.result())
    return [row for _, entries in completed for row in entries]


def run(args, ledger, bundle, layout):
    root = args.output
    release_match = root / "asset-release-match.json"
    if not release_match.exists():
        raise ValueError("Verify the frozen baselines against the active release before starting.")
    release = load(release_match)
    if release.get("bundle") != bundle or release.get("revision") != current_release():
        raise ValueError("Verify the frozen baselines against the active release before starting.")
    pilots = load(root / "pilots.json")
    if len(pilots) != 8 or any("fit" not in report for report in pilots.values()):
        raise ValueError("Complete the rollout and fit pilots on both hosts before starting.")
    parity = load(root / "parity.json")
    if len(parity) != len(COUNTS) or any(not result["withinBudget"] for result in parity.values()):
        raise ValueError("The frozen baselines need successful production selector checks.")
    plan = prepare(root, ledger, bundle)
    stage(args, bundle)
    start = ledger.start(bundle)
    for trial in plan["experiments"]:
        path = root / "first-block" / (trial["name"] + ".json")
        if path.exists():
            continue
        common = {key: value for key, value in trial.items() if key not in ("name", "screen", "confirm")}
        screen = estimate(bank(args, ledger, layout, dict(common, phase="screen", until=start + 7 * DAY), **trial["screen"]))
        confirmation = None
        if screen["gain"] > 0:
            confirmation = review(
                bank(args, ledger, layout, dict(common, phase="confirm", until=start + 7 * DAY), **trial["confirm"]),
                versus_shipped=False,
            )
        save(path, {"screen": screen, "confirmation": confirmation})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--callisto", default="aragos@192.168.86.44")
    parser.add_argument("--remote-base", default="/home/aragos/aor-worker/hard-campaign-preflight")
    args = parser.parse_args()
    args.output = args.output.resolve()
    with (args.output / "coordinator.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ledger = Ledger(args.output / "campaign.sqlite")
        bundle, layout = package(args.output)
        if args.action == "prepare":
            prepare(args.output, ledger, bundle)
        else:
            try:
                run(args, ledger, bundle, layout)
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
                sys.exit(str(error))
        print(json.dumps(ledger.status(), indent=2))


if __name__ == "__main__":
    main()
