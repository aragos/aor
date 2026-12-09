"""Freeze and rehearse the 28-day Hard campaign inputs without starting its clock."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from campaign import FILES, load, remote, save
from ledger import DealLayout, Ledger
from worker import canonical, execute, identity

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
COUNTS = (3, 4, 5, 6)
VERSIONS = "web/public/assets/automata"
RELEASE_ASSETS = {
    3: "aor-hard-2026-11-22-2/three-player-model.json",
    4: "aor-hard-2026-11-22-1/four-player-model.json",
    5: "aor-hard-2026-11-22-2/five-player-model.json",
    6: "aor-hard-2026-11-20-1/broad-model.json",
}
CPU_PYTHON = Path.home() / "Projects/aor/.aor-training/venvs/purchase-cpu-20261111/bin/python"
GPU_PYTHON = "/home/aragos/aor-worker/venvs/purchase-value-cuda-20261111/bin/python"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", PROJECT, *args])


def release_inputs(revision):
    files = {count: git("show", f"{revision}:{VERSIONS}/{path}") for count, path in RELEASE_ASSETS.items()}
    selector = git("show", f"{revision}:web/src/ai/hardCheckpoints.ts")
    for count, data in files.items():
        if digest(data).encode() not in selector:
            raise ValueError(f"The selected release does not declare the {count}-seat asset digest.")
    return files


def layout_from(lib):
    result = subprocess.check_output([
        "java", "-cp", str(lib / "*"), "dev.aragos.aor.training.TrainingMainKt", "checkpoint-layout",
    ])
    return json.loads(result)


def import_specifications(args, ledger):
    if not args.history or not args.transfer_plan:
        raise ValueError("Preparation requires the previous league and transfer deal history.")
    for source in args.history:
        if source.is_dir():
            source_specs = [load(path) for path in sorted(source.glob("jobs/*/spec.json"))]
            if not source_specs:
                raise ValueError(f"No dispatched job specs found in {source}.")
            specs = source_specs
        else:
            specs = [json.loads(line) for line in source.read_bytes().splitlines()]
        ledger.import_history(str(source.resolve()), specs)
    transfer = load(args.transfer_plan)
    first, last = transfer["screenRepetitions"]
    ledger.import_history("frozen transfer plan", [
        {"first": first, "repeats": last - first + 1},
        transfer["confirmation"],
        *transfer["sealed"],
    ])


def freeze(args):
    root = args.output
    target = root / "bundle"
    if not args.checkpoint_ref:
        raise ValueError("Preparation requires the source revision for the four launch baselines.")
    revision = git("rev-parse", args.checkpoint_ref).decode().strip()
    assets = release_inputs(revision)
    if not target.exists():
        with TemporaryDirectory(dir=root) as temp:
            staged = Path(temp) / "bundle"
            shutil.copytree(PROJECT / "training/build/install/training/lib", staged / "lib")
            shutil.copytree(PROJECT / "server/build/install/server/lib", staged / "browser/lib")
            shutil.copytree(
                PROJECT / "ai/build/dist/js/productionLibrary", staged / "browser/js",
                ignore=shutil.ignore_patterns("*.map"),
            )
            shutil.copytree(PROJECT / VERSIONS / "aor-hard-2026-11-20-1", staged / "assets")
            for suffix in ("*.py", "*.java", "*.mjs"):
                for path in HERE.glob(suffix):
                    if not path.name.startswith("test_"):
                        shutil.copyfile(path, staged / path.name)
            (staged / "released").mkdir()
            baselines = {}
            for count, asset in assets.items():
                old = load(staged / "assets" / FILES[count])
                new = json.loads(asset)
                if {k: v for k, v in new.items() if k != "marketProfile"} != old:
                    raise ValueError(f"The {count}-seat release changes the pinned base model.")
                (staged / "released" / f"{count}.json").write_bytes(asset)
                baselines[count] = {
                    "path": RELEASE_ASSETS[count], "sha256": digest(asset),
                    "policy": new.get("marketProfile", "market"),
                }
            layout = layout_from(staged / "lib")
            DealLayout(layout)
            save(staged / "layout.json", layout)
            save(staged / "baselines.json", {"source": revision, "counts": baselines})
            save(staged / "manifest.json", {
                path.relative_to(staged).as_posix(): digest(path.read_bytes())
                for path in sorted(staged.rglob("*")) if path.is_file()
            })
            staged.rename(target)
    new_hashes = {str(count): digest(data) for count, data in assets.items()}
    pinned = load(target / "baselines.json")
    if {count: entry["sha256"] for count, entry in pinned["counts"].items()} != new_hashes:
        raise ValueError("Use a fresh output directory to change the frozen launch baselines.")


def package(root):
    bundle = root / "bundle"
    manifest = load(bundle / "manifest.json")
    for name, value in manifest.items():
        if digest((bundle / name).read_bytes()) != value:
            raise ValueError(f"The campaign bundle changed at {name}.")
    return identity(manifest), DealLayout(load(bundle / "layout.json"))


def stage(args, bundle, *, include_browser=False):
    args.remote_root = f"{args.remote_base.rstrip('/')}/{bundle[:20]}"
    remote(args, ["mkdir", "-p", args.remote_root + "/bundle"], timeout=30)
    exclusions = ["--exclude=__pycache__/"]
    if not include_browser:
        exclusions.append("--exclude=browser/")
    subprocess.run([
        "rsync", "-az", "-e", "ssh -o BatchMode=yes -o ConnectTimeout=8",
        *exclusions,
        str(args.output / "bundle") + "/", f"{args.callisto}:{args.remote_root}/bundle/",
    ], check=True, timeout=300)


def worker_receipt(args, job, host):
    relative = f"jobs/{identity(job)}/receipt.gz"
    if host == "mac":
        path = args.output / relative
        return path.read_bytes() if path.is_file() else None
    remote_path = args.remote_root + "/" + relative
    return remote(args, ["sh", "-c", f"if test -f {shlex.quote(remote_path)}; then cat {shlex.quote(remote_path)}; fi"],
                  timeout=30) or None


def run_worker(args, job, host):
    if host == "mac":
        return execute(args.output, job, host).read_bytes()
    return remote(
        args, ["python3", args.remote_root + "/bundle/worker.py", args.remote_root, host],
        canonical(job), timeout=max(30, job["until"] - time.time() + 30),
    )


def recover(args, job, ledger, layout):
    receipt, attempts = ledger.lookup(job)
    if receipt:
        return receipt
    for attempt, host in attempts:
        try:
            receipt = worker_receipt(args, job, host)
        except (OSError, subprocess.SubprocessError):
            continue
        if receipt:
            return ledger.credit(job, attempt, receipt, layout.validate(job, receipt))
    return None


def rehearse(args, ledger, bundle, layout):
    root = args.output
    stage(args, bundle)
    baselines = load(root / "bundle/baselines.json")["counts"]
    clock = root / "pilot-deadline.json"
    if not clock.exists():
        save(clock, int(time.time()) + 3600)
    deadline = load(clock)

    def pilot_host(host):
        reports = {}
        for (count, worker), job in jobs.items():
            if worker != host:
                continue
            name = f"pilot-{count}-{host}"
            receipt = recover(args, job, ledger, layout)
            if receipt is None:
                ledger.charge(job, host, len(layout.expected(job)) * 4 * job["futures"], week=-1)
                # Leave the worker receipt uncredited, then recover it as on restart.
                run_worker(args, job, host)
                receipt = recover(args, job, Ledger(ledger.path), layout)
            if receipt is None:
                raise RuntimeError(f"The {host} receipt could not be recovered.")
            rows = json.loads(gzip.decompress(receipt))["rows"]
            report = {
                "origins": len(rows), "games": sum(row["games"] for row in rows),
                "eligible": sum(bool(row["alternatives"]) for row in rows),
                "incumbentChanges": sum(row["incumbentChanged"] for row in rows),
            }
            if not report["eligible"]:
                raise ValueError(f"No legal counterfactuals were collected for {name}.")
            if host == "mac":
                fit = subprocess.check_output(
                    [args.cpu_python, root / "bundle/fit.py", "cpu"],
                    input=canonical(rows), timeout=120,
                )
            else:
                fit = remote(args, [args.gpu_python, args.remote_root + "/bundle/fit.py", "cuda"],
                             canonical(rows), timeout=120)
            report["fit"] = json.loads(fit)
            reports[name] = report
            print(name, json.dumps({k: v for k, v in report.items() if k != "fit"}), flush=True)
        return reports

    jobs = {}
    # Reserve in fixed order; host availability must not influence deal assignment.
    for count in COUNTS:
        policy = baselines[str(count)]["policy"]
        for host in ("mac", "callisto"):
            spec = dict(
                bundle=bundle, count=count, pilot=True, phase="pilot-rollout", final=False,
                control=policy, candidate=policy, adopter=policy, futures=2, until=deadline,
            )
            first = ledger.reserve(f"pilot-{count}-{host}", 12, spec)
            jobs[count, host] = dict(spec, first=first, repeats=12)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = {name: report for reports in pool.map(pilot_host, ("mac", "callisto"))
                   for name, report in reports.items()}
    if not all(
        sum(report["incumbentChanges"] for name, report in reports.items() if name.endswith(host)) > 0
        for host in ("mac", "callisto")
    ):
        raise ValueError("Each host must pilot some corrected incumbent decisions.")
    save(root / "pilots.json", reports)
    return reports


def parity(args):
    root = args.output
    package(root)
    bundle = root / "bundle"
    checks = {}
    for count in COUNTS:
        checks[count] = json.loads(subprocess.check_output([
            "node", bundle / "browser-parity.mjs", bundle, str(count),
            bundle / "assets" / FILES[count], bundle / "released" / f"{count}.json", "true",
        ], timeout=600))
        print(count, checks[count], flush=True)
    save(root / "parity.json", checks)


def current_release():
    refs = git("ls-remote", "--exit-code", "origin", "refs/heads/release").decode().split()
    return refs[0]


def validate_release(args):
    if not args.checkpoint_ref:
        raise ValueError("Specify the verified release revision containing the launch models.")
    revision = git("rev-parse", args.checkpoint_ref).decode().strip()
    if revision != current_release():
        raise ValueError("The supplied revision is not the active Git release revision.")
    pinned = load(args.output / "bundle/baselines.json")["counts"]
    for count, asset in release_inputs(revision).items():
        if digest(asset) != pinned[str(count)]["sha256"]:
            raise ValueError(f"The {count}-seat release differs from the piloted baseline.")
    bundle, _ = package(args.output)
    save(args.output / "asset-release-match.json", {"revision": revision, "bundle": bundle})


def backup(args, ledger):
    bundle, _ = package(args.output)
    stage(args, bundle, include_browser=True)
    with TemporaryDirectory(dir=args.output) as temp:
        target = Path(temp) / "campaign.sqlite"
        with closing(sqlite3.connect(target)) as output, closing(ledger.connect()) as source:
            source.backup(output)
        subprocess.run([
            "rsync", "-az", "-e", "ssh -o BatchMode=yes -o ConnectTimeout=8",
            str(target), f"{args.callisto}:{args.remote_root}/campaign.sqlite",
        ], check=True, timeout=300)
        uploaded = remote(args, ["sha256sum", args.remote_root + "/campaign.sqlite"], timeout=30)
        if uploaded.decode().split()[0] != digest(target.read_bytes()):
            raise ValueError("The uploaded SQLite snapshot did not verify.")
    reports = [
        args.output / name for name in (
            "first-block.json", "pilots.json", "pilot-deadline.json", "parity.json",
            "asset-release-match.json", "pilot-paired-bank.json", "rehearsal-result.json",
            "status.json", "population.json", "completed.json", "incomplete-finals.json",
        ) if (args.output / name).is_file()
    ]
    reports += [
        args.output / name for name in ("development", "fits", "sealed", "coordinator")
        if (args.output / name).is_dir()
    ]
    if reports:
        subprocess.run([
            "rsync", "-arz", "-e", "ssh -o BatchMode=yes -o ConnectTimeout=8",
            *map(str, reports), f"{args.callisto}:{args.remote_root}/",
        ], check=True, timeout=300)
    print("Verified backup", f"{args.callisto}:{args.remote_root}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "pilot", "parity", "verify-release-assets", "backup", "status"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--checkpoint-ref")
    parser.add_argument("--history", type=Path, action="append", default=[])
    parser.add_argument("--transfer-plan", type=Path)
    parser.add_argument("--callisto", default="aragos@192.168.86.44")
    parser.add_argument("--remote-base", default="/home/aragos/aor-worker/hard-campaign-preflight")
    parser.add_argument("--cpu-python", default=str(CPU_PYTHON))
    parser.add_argument("--gpu-python", default=GPU_PYTHON)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "coordinator.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ledger = Ledger(args.output / "campaign.sqlite")
        if args.action == "prepare":
            import_specifications(args, ledger)
            freeze(args)
            bundle, _ = package(args.output)
            print("Package", bundle)
        elif args.action == "pilot":
            bundle, layout = package(args.output)
            rehearse(args, ledger, bundle, layout)
        elif args.action == "parity":
            parity(args)
        elif args.action == "verify-release-assets":
            package(args.output)
            validate_release(args)
        elif args.action == "backup":
            backup(args, ledger)
        print(json.dumps(ledger.status(), indent=2))


if __name__ == "__main__":
    main()
