"""Run the frozen November four-player positive control on 256 fresh deals."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import statistics
import subprocess
import tempfile
import zipfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("evidence", "bundle", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = bundle / "manifest.json"
    evidence_hash = digest(args.evidence)
    bundle_hash = digest(manifest)
    if evidence_hash != "e660f3013015fbdf685a6bfc7cc8be64c3d8d81e685bd09b729a57321be84ad6":
        raise ValueError("Expected the original November 29 evidence archive")
    if bundle_hash != "a17728fe6e313191116aa6c39c43ea51bf8b164f3201a3592bb4cf0876aaa07a":
        raise ValueError("Expected the frozen November campaign evaluator")
    for name, expected in json.loads(manifest.read_text()).items():
        if name.startswith("lib/") or name == "released/4.json":
            if digest(bundle / name) != expected:
                raise ValueError(f"Frozen bundle file has changed: {name}")
    fresh = set(range(1620600000, 1620600256))
    with zipfile.ZipFile(args.evidence) as archive, tempfile.TemporaryDirectory() as tmp:
        for name in ("pilot", "adoption", "guard", "trace"):
            with archive.open(f"experiments/{name}.csv") as entries:
                seeds = {int(row["seed"]) for row in csv.DictReader(io.TextIOWrapper(entries))}
            if seeds & fresh:
                raise ValueError(f"Fresh seeds overlap the historical {name} pilot")
        sources = []
        for name in ("Adoption.java", "Pilot.java"):
            path = Path(tmp) / name
            path.write_bytes(archive.read(f"source/{name}"))
            sources.append(path)
        jars = str(bundle / "lib" / "*")
        sources.append(Path(__file__).with_name("HistoricalControl.java"))
        subprocess.run(["javac", "-d", tmp, "-cp", jars, *sources], check=True)
        raw = out / "games.csv"
        with raw.open("w") as output:
            subprocess.run(["java", "-Xmx2g", "-XX:ActiveProcessorCount=2", "-cp",
                            f"{tmp}:{jars}", "HistoricalControl", bundle], stdout=output,
                           check=True)
    arms = {}
    with raw.open() as source:
        for row in csv.DictReader(source):
            arms.setdefault(int(row["arm"]), {})[int(row["seed"])] = float(row["winShare"])
    if set(arms) != {0, 1, 2, 3} or any(set(sample) != fresh for sample in arms.values()):
        raise ValueError("The four arms must each complete the 256 frozen paired deals")
    summary = {"pairs": len(fresh), "games": 4 * len(fresh), "evidence_sha256": evidence_hash,
               "manifest_sha256": bundle_hash, "seed_start": min(fresh), "seed_end": max(fresh),
               "focal_win_fraction": {k: statistics.mean(v.values()) for k, v in arms.items()},
               "contrasts_pp": {}}
    formulas = {"card": [-1, 1, 0, 0], "floor": [-1, 0, 1, 0], "both": [-1, 0, 0, 1],
                "interaction": [1, -1, -1, 1]}
    for name, weights in formulas.items():
        values = [100 * sum(w * arms[i][s] for i, w in enumerate(weights)) for s in fresh]
        mean = statistics.mean(values)
        half_width = 1.96 * statistics.stdev(values) / math.sqrt(len(fresh))
        summary["contrasts_pp"][name] = {"estimate": mean, "paired_95_wald":
                                         [mean - half_width, mean + half_width]}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
