"""Package the release, behavioral rivals and evaluator into an immutable campaign directory."""

import csv
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from race import COUNTS


HERE = Path(__file__).resolve().parent
JAVA_MAIN = "dev.aragos.aor.training.FeedbackWorker"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15",
       "-o", "ServerAliveCountMax=3"]
DEFAULT_HOST = "aragos@192.168.86.44"
REMOTE_BASE = "aor-worker/human-feedback"
ASSETS = {4: "aor-hard-2026-11-22-1/four-player-model.json",
          5: "aor-hard-2026-11-22-2/five-player-model.json",
          6: "aor-hard-2026-11-20-1/broad-model.json"}


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(encoded(value))
        temp = Path(handle.name)
    os.replace(temp, path)


def recorded_schedules(export, study):
    summary = json.loads((study / "summary.json").read_bytes())
    data = export.read_bytes()
    if sha(data) != summary["export_sha256"]:
        raise ValueError("The human export differs from the replay-audited source.")
    games = json.loads(data)["games"]
    groups = {str(n): defaultdict(list) for n in COUNTS}
    with (study / "observed-games.csv").open() as handle:
        for row in csv.DictReader(handle):
            if row["cohort"] != "mixed" or row["status"] != "FINISHED":
                continue
            game = games[int(row["export_row"]) - 1]
            human, = [p["id"] for p in game["header"]["players"]
                      if not re.fullmatch(r"Automated\s+\d+", p["name"], re.I)]
            bids = [int(entry.rsplit(" ", 1)[1]) for entry in game["entries"]
                    if re.fullmatch(re.escape(human) + r": buy-tokens \d+", entry)]
            if not bids:
                raise ValueError("A completed mixed-game schedule has no token purchases.")
            groups[row["seats"]][row["human_label"]].append(bids)
    if not all(groups.values()):
        raise ValueError("Every target seat count requires recorded bidding schedules.")
    return {n: [participants[p] for p in sorted(participants)] for n, participants in groups.items()}


def history(study):
    excluded = set()
    examples = defaultdict(dict)
    with ZipFile(study / "evidence.zip") as archive:
        for path in archive.namelist():
            if not path.startswith("experiments/") or not path.endswith(".csv"):
                continue
            with archive.open(path) as source:
                for row in csv.DictReader(io.TextIOWrapper(source)):
                    seed = int(row["seed"])
                    excluded.add(seed)
                    if path == "experiments/guard.csv" and int(row["n"]) in COUNTS:
                        key = tuple(int(row[k]) for k in ("n", "i", "seed", "focal"))
                        examples[key][int(row["mode"])] = float(row["focalWin"])
    reference = []
    for n in COUNTS:
        changes = [(k, scores) for k, scores in sorted(examples.items())
                   if k[0] == n and scores[0] != scores[2]]
        if len(changes) < 2:
            raise ValueError("Expected reference games where the late bid changed the outcome.")
        for (_, index, seed, seat), scores in changes[:2]:
            reference.append(dict(count=n, index=index, seed=seed, seat=seat, scores=scores))
    return sorted(excluded), reference


def package(args):
    repo = HERE.parents[1]
    args.run.mkdir(parents=True, exist_ok=True)
    dest = args.run / "bundle"
    if dest.exists():
        raise ValueError("This campaign already has a frozen bundle. Use run or a new directory.")
    match = json.loads((args.archive / "asset-release-match.json").read_bytes())
    release = subprocess.check_output(["git", "rev-parse", "release"], cwd=repo, text=True).strip()
    if release != match["revision"]:
        raise ValueError("The release moved. Re-establish the incumbent and pilot parity before preparing.")
    excluded, reference = history(args.study)
    schedules = recorded_schedules(args.export, args.study)
    if not 1 <= args.wave <= 512:
        raise ValueError("Choose a distinct positive wave number no greater than 512.")
    with tempfile.TemporaryDirectory(dir=args.run) as scratch:
        bundle = Path(scratch) / "bundle"
        assets = bundle / "assets"
        assets.mkdir(parents=True)
        shutil.copytree(repo / "training/build/install/training/lib", bundle / "lib")
        shutil.copytree(repo / "server/build/install/server/lib", bundle / "browser/lib")
        shutil.copytree(repo / "ai/build/dist/js/productionLibrary", bundle / "browser/js",
                        ignore=shutil.ignore_patterns("*.map"))
        (bundle / "runner").mkdir()
        for name in ("bundle.py", "race.py", "campaign.py", "playtest.py", "browser-parity.mjs",
                     "CheckCheckpointParity.java", "PatronageCases.java"):
            shutil.copyfile(HERE / name, bundle / "runner" / name)
        for n in COUNTS:
            path = "web/public/assets/automata/" + ASSETS[n]
            original = subprocess.check_output(["git", "show", f"{release}:{path}"], cwd=repo)
            if original != (args.archive / "bundle/released" / f"{n}.json").read_bytes():
                raise ValueError(f"The released {n}-seat asset differs from the campaign reference.")
            (assets / f"{n}-release.json").write_bytes(original)
            for name in ("cards", "bid", "bid-cards"):
                model = json.loads(original)
                if name != "cards":
                    model["lateTokenFloor"] = True
                if name != "bid":
                    model["weights"]["action.buy-card"] = 1.0e5
                save(assets / f"{n}-{name}.json", model)
        prior = (args.archive / "sealed/6-finalist.json").read_bytes()
        qualified = json.loads((args.archive / "sealed/6.json").read_bytes())
        registration = json.loads((args.archive / "sealed/registration.json").read_bytes())
        if not (qualified["qualified"] and sha(prior) == qualified["sha256"]
                == registration["finalists"]["6"]["sha256"] and registration["bundle"] == match["bundle"]):
            raise ValueError("The six-player comparator must match the registered qualified finalist.")
        (assets / "6-prior.json").write_bytes(prior)
        cases = json.loads(subprocess.check_output(
            ["java", "-Xmx1g", "-cp", str(bundle / "lib/*"), bundle / "runner/PatronageCases.java",
             args.export], timeout=180))
        observed = json.loads((args.study / "summary.json").read_bytes())["mixed_totals"]
        if (len(cases) != observed["paid_claims"] or sum(c["fee"] for c in cases) != observed["paid_fees"]
                or sum(not c["boughtMatchingDiscountSameTurn"] for c in cases) != observed["unused_paid_claims"]):
            raise ValueError("The reconstructed paid claims differ from the independently audited export.")
        save(bundle / "patronage-cases.json", cases)
        with ZipFile(args.study / "compute-study.zip") as research:
            curve = json.loads(research.read("compute-summary.json"))
        save(bundle / "expansion-baseline.json", dict(
            archivedCurve=curve["expansion_training_curve"], initialIndependentOrigins=2048,
            nextIndependentOrigins=4096, queueWhen="New features, policy, or rollout target to compare",
        ))
        save(bundle / "plan.json", dict(wave=args.wave, release=release, releasePolicy="aor-hard-2026-11-22-2",
                                        schedules=schedules, excludedSeeds=excluded, reference=reference))
        files = {p.relative_to(bundle).as_posix(): sha(p.read_bytes()) for p in sorted(bundle.rglob("*"))
                 if p.is_file()}
        save(bundle / "manifest.json", files)
        bundle.rename(dest)
    return verified(dest)[0]


def verified(bundle):
    raw = (bundle / "manifest.json").read_bytes()
    files = json.loads(raw)
    for path, digest in files.items():
        if sha((bundle / path).read_bytes()) != digest:
            raise ValueError(f"Frozen campaign file differs: {path}")
    # An extra jar would also enter Java's wildcard classpath.
    actual = {str(p.relative_to(bundle)) for p in bundle.rglob("*") if p.is_file()
              and "__pycache__" not in p.parts and p != bundle / "manifest.json"}
    if actual != set(files):
        raise ValueError("Frozen campaign contains missing or unregistered files.")
    return sha(raw), json.loads((bundle / "plan.json").read_bytes())


def remote_directory(identity):
    return REMOTE_BASE + "/" + identity


def stage_remote(bundle, identity, host):
    if not re.fullmatch(r"[A-Za-z0-9_.@-]+", host) or host.startswith("-"):
        raise ValueError("The worker address must be one SSH host.")
    target = remote_directory(identity)
    subprocess.run([*SSH, host, f"mkdir -p {target}"], check=True, timeout=25)
    # Only the JVM, candidate assets and their hashes travel. No player/game identifiers or logs.
    subprocess.run(["rsync", "-az", "-e", shlex.join(SSH), str(bundle / "lib"), str(bundle / "assets"),
                    f"{host}:{target}/"], check=True, timeout=240)
    files = json.loads((bundle / "manifest.json").read_bytes())
    worker_files = {k: v for k, v in files.items() if k.startswith(("assets/", "lib/"))}
    check = ("import hashlib,json,pathlib,sys; p=pathlib.Path(sys.argv[1]); m=json.load(sys.stdin); "
             "a={str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() "
             "for d in ('lib','assets') for f in (p/d).iterdir() if f.is_file()}; "
             "sys.exit(0 if a==m else 'Remote worker bundle hash mismatch')")
    subprocess.run([*SSH, host, shlex.join(["python3", "-c", check, target])], input=encoded(worker_files),
                   check=True, timeout=60)
