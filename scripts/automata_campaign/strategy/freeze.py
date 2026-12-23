"""Freeze a new comparison of the December challenger against the current Hard routes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CAMPAIGN = "e031ef1ac78214b1f0510505d782f9f50b2c833d0fef9dfa51b45a3395ebe726"
CONTROLLER = "7ea962bee2f69deadbea1c16b79b522f45193d2de28b97e788fa147910203afc"
# Keep the original implementation of the statistical tests, model selection lock,
# seat allocation, receipt validation, per-deal charging and transport.
MODULES = ("design", "diagnosis", "evidence", "experiments", "fit", "learning", "ledger",
           "pilot", "program", "progress", "protocol", "purchases", "qualification",
           "runner", "streams", "study_design")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def manifest(directory, expected):
    path = directory / "manifest.json"
    if digest(path) != expected:
        raise ValueError(f"Unexpected source manifest in {directory}")
    return read(path)


def snapshot(source, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    if digest(target) != expected:
        raise ValueError(f"Input changed since verification: {source}")


def reference(evidence):
    release = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    parity = read(evidence / "parity.json")
    if not (parity["passed"] and parity["release"] == release and len(parity["seeds"]) == 228):
        raise ValueError("Verify current Hard, rules and routing on this checkout before packaging")
    return parity


def build(runtime, jdk, parity, prior):
    for folder, pattern, name, hashes in (
        (ROOT / "server/build/install/server/lib", "*.jar", "lib", parity["libraries"]),
        (HERE.parent / "arena", "*.java", "source", parity["sources"]),
    ):
        files = sorted(folder.glob(pattern))
        if not files or {p.name for p in files} != set(hashes):
            raise ValueError(f"The {name} inventory differs from parity")
        for path in files:
            snapshot(path, runtime / name / path.name, hashes[path.name])
    for key, sha in prior["hashes"].items():
        if key.startswith("runtime/assets/"):
            asset = ROOT / "web/public/assets/automata" / Path(key).relative_to("runtime/assets")
            snapshot(asset, runtime.parent / key, sha)
    subprocess.run([jdk / "bin/javac", "-proc:none", "--release", "21", "-cp",
                    f"{runtime}/lib/*", "-d", runtime / "classes",
                    *sorted((runtime / "source").glob("*.java"))], check=True)


def historical_inputs(source, prior, runtime):
    """Load only original code verified by the pinned manifest, in a clean private tree."""
    for stem in (*MODULES, "purchase-v1"):
        name = stem + (".json" if stem == "purchase-v1" else ".py")
        snapshot(source / "runtime" / name, runtime / name, prior["hashes"]["runtime/" + name])
    # Reconstruct the old research source layout only while enumerating previous deal IDs.
    # Neither the bootstrap modules nor any historical run directory enter the worker bundle.
    history = runtime.parent.parent / "history"
    for key, target in (("freeze.py", "original.py"), ("prepare.py", "prepare.py"),
                        ("purchase-v1.json", "purchase-v1.json"),
                        ("source/PurchaseOptions.java", "../arena/PurchaseOptions.java")):
        snapshot(source / "runtime" / key, history / target, prior["hashes"]["runtime/" + key])
    sys.path[:0] = [str(runtime), str(history)]


def allocate(prior, excluded):
    """Pick a disjoint interval of the same 48-bit permutation as the entire prior run."""
    import streams

    old = prior["streams"]
    if (old["capacity"] != streams.CAPACITY or old["stride"] % 2 != 1 or old["mix"] % 2 != 1):
        raise ValueError("Expected the original bijective deal allocation")
    # Every old address is in [0, capacity). Never wrap the new interval past 2**48.
    while True:
        first = streams.CAPACITY + secrets.randbelow(streams.SPACE - 2 * streams.CAPACITY + 1)
        offset = (old["offset"] + first * old["stride"]) & streams.MASK
        allocation = dict(old, offset=offset, first=first, excluded=len(excluded))
        if not streams._overlaps(allocation, excluded):
            return allocation


def fresh_deals(prior, pilot, study, verification_seeds):
    import original

    manifest(pilot, prior["pilot"])
    comparison = manifest(study, prior["study"])
    for name in ("four.json", "routed.json", "parity.json"):
        key = "runtime/" + name
        if digest(study / key) != comparison["hashes"][key]:
            raise ValueError(f"Prior verification input changed in {key}")
    excluded = set(original.excluded_seeds(pilot, study, comparison))
    if len(excluded) != prior["streams"]["excluded"]:
        raise ValueError("The earlier seed exclusions could not be reproduced")
    return allocate(prior, excluded.union(verification_seeds))


def candidate_from(source):
    import design

    candidate = read(source / "candidate.json")
    if (candidate["manifest"] != CAMPAIGN or candidate["digest"] != CONTROLLER
            or design.fingerprint(candidate["controller"]) != CONTROLLER):
        raise ValueError("The original frozen candidate changed")
    return candidate["controller"]


def freeze(out, source, jdk, evidence, pilot, study):
    if out.exists():
        raise FileExistsError(f"Use a new qualification directory instead of {out}")
    prior = manifest(source, CAMPAIGN)
    parity = reference(evidence)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp) / "run"
        runtime = root / "runtime"
        historical_inputs(source, prior, runtime)
        controller = candidate_from(source)
        allocation = fresh_deals(prior, pilot, study, parity["seeds"])
        build(runtime, jdk, parity, prior)
        shutil.copyfile(HERE / "campaign.py", runtime / "campaign.py")
        cells = [dict(cell, rebuiltMarkerBonus="include") for cell in prior["cells"]]
        fixtures = {}
        for idx, row in enumerate(cells):
            # The previous purchase mask is used only for representative verification games.
            route = row["count"], row["activeVersion"], idx in prior["priorEligible"]
            fixtures.setdefault(route, idx)
        hashes = {str(path.relative_to(root)): digest(path)
                  for path in runtime.rglob("*") if path.is_file()}
        config = dict(smoke=False, release=parity["release"], prior=CAMPAIGN,
                      controller=controller, digest=CONTROLLER, java=str(jdk / "bin/java"),
                      streams=allocation, cells=cells, hashes=hashes, fixtureCells=list(fixtures.values()),
                      parity=digest(evidence / "parity.json"), verification=parity["seeds"])
        snapshot(evidence / "parity.json", root / "parity.json", config["parity"])
        (root / "manifest.json").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        root.rename(out)
    print(f"Frozen qualification in {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--campaign", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, default=ROOT / "build/strategy-reference")
    parser.add_argument("--pilot", type=Path)
    parser.add_argument("--study", type=Path)
    args = parser.parse_args()
    source = args.campaign.resolve()
    pilot = args.pilot or source.parent / "purchase-pilot-20261217"
    study = args.study or source.parent / "purchase-qualification-20261218"
    freeze(args.out.resolve(), source, args.jdk.resolve(), args.evidence.resolve(),
           pilot.resolve(), study.resolve())


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    os.umask(0o077)
    main()
