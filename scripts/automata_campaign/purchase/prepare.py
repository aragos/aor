"""Create a new, immutable experiment from installed artifacts and hosted parity evidence."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess

if __package__:
    from . import protocol, study_design as design
    from .pilot import digest, read, save
else:
    import protocol
    import study_design as design
    from pilot import digest, read, save

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def pilot_streams(pilot_dir):
    """Check the source weights, features and every pilot seed including fork streams."""
    manifest = read(pilot_dir / "manifest.json")
    status = read(pilot_dir / "status.json")
    if (status["state"] != "complete" or status["plan"] != protocol.BANKS
            or digest(pilot_dir / "model.json") != design.PILOT_SHA):
        raise ValueError("Qualification requires the completed original purchase pilot")
    model = read(pilot_dir / "model.json")
    if read(HERE / "purchase-v1.json") != {k: model[k] for k in ("weights", "threshold")}:
        raise ValueError("The frozen learner must use the original coefficients and threshold")
    source = "runtime/source/PurchaseOptions.java"
    if digest(HERE.parent / "arena/PurchaseOptions.java") != manifest["hashes"][source]:
        raise ValueError("The evaluator must use the pilot feature implementation")
    for stage, cohorts in protocol.BANKS.items():
        for group, size in cohorts.items():
            for i in range(size):
                job = protocol.request(manifest, stage, group, i, model)
                yield job["seed"]
                yield job["sampleSeed"]
                yield from job["futures"]


def study_inputs(runtime, evidence, pilot_dir, config):
    for name in ("study.py", "study_design.py", "qualification.py", "purchase-v1.json", "STUDY.md"):
        shutil.copy2(HERE / name, runtime / name)
    shutil.copy2(evidence / "routed.json", runtime / "routed.json")
    config["cells"] = design.cells(read(evidence / "public-parity.json")["openings"])
    excluded = set(pilot_streams(pilot_dir))
    excluded.update(range(0x425257000000, 0x425257000040))  # Separate browser measurements.
    excluded.update(f["request"]["seed"] for f in read(runtime / "routed.json"))
    config["audit"] = design.check_streams(config, excluded)
    config["pilotSha256"] = design.PILOT_SHA
    save(runtime / "cells.json", config["cells"])


def prepare(out, jdk, evidence, pilot_dir=None):
    parity = read(evidence / "parity.json")
    manifest = read(evidence / "checkout-manifest.json")
    openings = evidence / "public-parity.json"
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if not (parity["passed"] and parity["mismatches"] == 0
            and revision == parity["releaseBase"] == manifest["release"]
            and parity["evidence"][openings.name] == digest(openings)):
        raise ValueError("Expected hosted and browser parity on the current revision")
    four = read(evidence / "four.json")
    focused = read(evidence / "four-parity.json")
    if focused["mismatches"] or focused["terminals"][0]["digest"] != four["digest"]:
        raise ValueError("Four-player fixture differs from the verified hosted game")
    for source in (HERE.parent / "arena").glob("*.java"):
        if digest(source) != parity["sha256"][str(source)]:
            raise ValueError(f"Repeat parity for the changed arena source {source.name}")
    out.mkdir(mode=0o700, parents=True)
    runtime = out / "runtime"
    runtime.mkdir()
    lib = runtime / "lib"
    shutil.copytree(ROOT / "server/build/install/server/lib", lib)
    if manifest["libraries"] != {p.name: digest(p) for p in lib.glob("*.jar")}:
        raise ValueError("The pilot must use the libraries verified by parity")
    for filename in ("pilot.py", "protocol.py", "learning.py", "README.md"):
        shutil.copy2(HERE / filename, runtime / filename)
    for filename in ("parity.json", "four.json", "four-parity.json", "checkout-manifest.json", "public-parity.json"):
        shutil.copy2(evidence / filename, runtime / filename)
    shutil.copytree(HERE.parent / "arena", runtime / "source")
    config = dict(release=revision, namespace=secrets.token_hex(16), java=str(jdk / "bin/java"))
    assets = ROOT / "web/public/assets/automata"
    models = ["aor-hard-2026-11-30-1/four-player-model.json"]
    if pilot_dir:
        study_inputs(runtime, evidence, pilot_dir, config)
        models.extend(("aor-hard-2026-11-22-2/three-player-model.json",
                       "aor-hard-2026-11-30-1/five-player-model.json",
                       "aor-hard-2026-12-01-1/six-player-model.json"))
    else:
        config["settings"] = protocol.settings(read(openings)["openings"])
    for model in models:
        target = runtime / "assets" / model
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(assets / model, target)
    subprocess.run([jdk / "bin/javac", "-proc:none", "--release", "21", "-cp", f"{lib}/*",
                    "-d", runtime / "classes", *sorted((runtime / "source").glob("*.java"))], check=True)
    hashes = {str(p.relative_to(out)): digest(p) for p in runtime.rglob("*") if p.is_file()}
    save(out / "manifest.json", dict(config, hashes=hashes))
    print(f"Frozen experiment in {out}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, default=ROOT / "build/purchase-reference")
    parser.add_argument("--qualify-pilot", type=Path,
                        help="Freeze a new transfer study using the completed pilot directory")
    args = parser.parse_args(argv)
    prepare(args.out.resolve(), args.jdk.resolve(), args.evidence.resolve(),
            pilot_dir=args.qualify_pilot)


if __name__ == "__main__":
    os.umask(0o077)
    main()
