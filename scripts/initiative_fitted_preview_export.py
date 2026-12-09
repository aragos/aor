"""Recheck the fitted opening mixture and both informed stress rivals before local play."""

import argparse
import hashlib
from pathlib import Path
import shutil

from initiative_campaign import interval, seed_bank
from initiative_mixed_preview_export import collect
from initiative_preview_export import BASE_SHA256, canonical, read, require, sha


PRIOR = "a5c2c88cf9d5de620304cd976c92c41dea5d1026e8cc9c27fe8436c98d917da4"
JARS = {
    "training.jar": "320aecc7b83d5f345b5645d7a9ef3df3011a35634f2b97ca7ea7c6bfb97bdebc",
    "ai-jvm.jar": "2ebca3249e337fe1c985c1dc6d8103f66eaf247078c2a790fd114e82f2e4a0c5",
    "core-jvm.jar": "65309eec1f0481301c20e7093c2c7b4c5a6ba17c73d48a809247475e14b47e5f",
}
TABLES = {
    "mixed-table": ("QUALIFIED", 640),
    "adaptive-table": ("REVEALED_UNDERCUT", 640),
    "familiar": ("REVEALED_UNDERCUT", 640),
    "17": ("REVEALED_UNDERCUT", 512),
    "21": ("REVEALED_UNDERCUT", 512),
}


def export(lab, prior, output):
    require(sha(prior / "manifest.json") == PRIOR
            and sha(prior / "incumbent/manifest.json") == BASE_SHA256,
            "This comparison requires the exact mixed-table human-play reference.")
    previous = read(prior / "qualification.json")["initiative"]
    fit = read(lab / "fit.json")
    report = read(lab / "result.json")
    winner, policy = report["winner"], report["configuration"]
    require(report["passed"] is True and winner == "capital-priority"
            and fit["candidates"][winner] == policy and fit["plan"]["baseline"] == previous,
            "The qualified policy must come from the prospectively selected opening family.")
    require(all(sha(lab / "lib" / name) == digest for name, digest in JARS.items()),
            "The run must retain the exact tested training, policy, and rules runtimes.")
    comparisons, methods, seeds = {}, [], set()
    for table, (mode, count) in TABLES.items():
        stress = table.isdecimal()
        label = f"opening-mixture-{'stress' if stress else 'evaluation'}-{table}"
        folder = lab / label
        method_file = folder / "method.json"
        method_hash = sha(method_file)
        method = read(method_file)
        require(method["stage"] == label and method["baseline"] == previous
                and method["configs"] == ({winner: policy} if stress else fit["candidates"])
                and all(method["runtime"][name] == digest for name, digest in JARS.items())
                and method["paired"] is False,
                "Every fresh comparison must bind the nominated policy and exact live reference.")
        if stress or table == "familiar":
            require(method["openingBidPrior"] == (int(table) if stress else 19)
                    and "initiativeLineup" not in method and "counterVariants" not in method,
                    "The familiar rival must start with the declared public bid forecast.")
        else:
            roster = fit["plan"]["rivals"]
            expected = [{"offset": int(offset), "policy": rival} for offset, rival in roster.items()
                        if table != "adaptive-table" or offset != "1"]
            require(method["initiativeLineup"] == {
                "kind": "public-initiative-heterogeneous-1", "rivals": expected
            }, "The mixed table must retain the declared fixed opponents.")
            if table == "adaptive-table":
                require(method["counterVariants"] == dict.fromkeys(
                    ("control", *fit["candidates"]), fit["plan"]["counter"]),
                    "The adaptive table must retain its previously trained rival.")
        bank = method["banks"][mode]
        require(bank == seed_bank(f"{label}/{mode}", count)
                and len(set(bank)) == count and seeds.isdisjoint(bank),
                "Every opening audit needs its own complete deterministic world bank.")
        seeds.update(bank)
        candidate, candidate_receipts = collect(folder, method_hash, method, mode, bank, winner, policy)
        control, control_receipts = collect(folder, method_hash, method, mode, bank, "control", previous)
        point = interval([candidate[index] - control[index] for index in range(count)])
        reported = report["stress"][table] if stress else report["outcomes"][winner][table]
        floor = -.025 if stress else 0.0
        require(point["mean"] == reported["mean"]
                and point["lower95"] == reported["lower95"]
                and (point["lower95"] >= floor if stress else point["lower95"] > floor),
                "Recomputed win margins must clear the fixed primary and stress thresholds.")
        comparisons[f"stress-{table}" if stress else table] = {
            "worlds": [{"seed": seed, "candidate": candidate[index], "control": control[index]}
                       for index, seed in enumerate(bank)],
            "evidenceSha256": hashlib.sha256(
                canonical(candidate_receipts | control_receipts)).hexdigest(),
        }
        methods.append(method_hash)
    method_hash = hashlib.sha256("".join(f"{digest}\n" for digest in methods).encode()).hexdigest()
    output.mkdir()
    shutil.copytree(prior / "incumbent", output / "incumbent")
    qualification = output / "qualification.json"
    qualification.write_bytes(canonical(dict(
        kind="public-initiative-fitted-opening-qualification-1", basePreviewSha256=BASE_SHA256,
        previousPreviewSha256=PRIOR, nativeJarSha256=JARS["training.jar"],
        auditMethodSha256=method_hash, initiative=policy, comparisons=comparisons,
    )))
    manifest = output / "manifest.json"
    manifest.write_bytes(canonical(dict(
        kind="coordinated-initiative-preview-1", schemaVersion=1,
        basePreview=dict(path="incumbent/manifest.json", sha256=BASE_SHA256),
        qualification=dict(path="qualification.json", sha256=sha(qualification)),
    )))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--prior-asset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(export(args.lab, args.prior_asset, args.output))
