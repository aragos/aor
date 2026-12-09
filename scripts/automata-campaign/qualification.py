"""Power, registration and release gates for independent sealed comparisons."""

from math import ceil
from statistics import NormalDist
import subprocess

from campaign import FILES, load, save
from readiness import digest
from scores import review
from worker import identity

ALPHA = .05 / 12
POWER = .80
EFFECT = .01
MIN_PAIRS = 16_384
MAX_PAIRS = 65_536
MAX_ASSET_BYTES = 150_000


def sample_size(setups, development):
    strata = 4 * setups
    z = NormalDist().inv_cdf(1 - ALPHA) + NormalDist().inv_cdf(POWER)
    # With no comparator-specific development estimate, use the maximum fixed bank.
    variance = development["pairs"] * development["se"] ** 2 if development else 1.0
    needed = ceil(variance * (z / EFFECT) ** 2)
    pairs = strata * ceil(min(MAX_PAIRS, max(MIN_PAIRS, needed)) / strata)
    return {"repeats": pairs // strata, "pairs": pairs, "requiredPairs": needed,
            "detectableGain": z * (variance / pairs) ** .5}


def freeze(root, bundle, populations, counts, *, pilot):
    path = root / "sealed" / "registration.json"
    if path.exists():
        registration = load(path)
        if registration["bundle"] != bundle:
            raise ValueError("The sealed registration identifies a different evaluator.")
        return registration
    release = load(root / "bundle/baselines.json")["counts"]
    entries = {}
    for count, population in populations.items():
        record = population.records[population.champion]
        candidate = record["policy"]
        if not pilot and record["family"] in ("release", "ancestor"):
            continue
        asset = load(root / "bundle" / "assets" / FILES[count])
        if isinstance(candidate, dict):
            asset["marketProfile"] = candidate
        exported = root / "sealed" / f"{count}-finalist.json"
        save(exported, asset)
        estimate = (record.get("evidence") or {}).get("againstRelease")
        controls = {
            "release": {"policy": population.release, "assetSha256": release[str(count)]["sha256"],
                        "allocation": sample_size(counts[count], estimate)},
            "legacy": {"policy": "shipped", "assetSha256": digest(
                (root / "bundle" / "assets" / FILES[count]).read_bytes()),
                       "allocation": sample_size(counts[count], None)},
        }
        if pilot:
            controls = {label: dict(data, allocation={"repeats": 2}) for label, data in controls.items()}
        entries[str(count)] = {"policy": candidate, "sha256": digest(exported.read_bytes()),
                               "archiveId": population.champion, "controls": controls,
                               "rival": population.release}
    registration = {"bundle": bundle, "finalists": entries, "alpha": ALPHA, "power": POWER,
                    "rosters": ["shipped", "market", "mixed", "prior"], "pilot": pilot}
    save(path, registration)
    return registration


def qualify(args, registration, evaluate, *, pilot):
    outcomes = {}
    root = args.output
    bundle = root / "bundle"
    for count, finalist in registration["finalists"].items():
        path = root / "sealed" / f"{count}.json"
        if path.exists():
            outcomes[count] = load(path)
            continue
        exported = root / "sealed" / f"{count}-finalist.json"
        if digest(exported.read_bytes()) != finalist["sha256"]:
            raise ValueError(f"The frozen {count}-seat finalist has changed.")
        reports = {}
        for label, comparator in finalist["controls"].items():
            rows = evaluate(f"sealed-{count}-{label}", int(count), finalist["policy"],
                            comparator["policy"], finalist["rival"],
                            comparator["allocation"]["repeats"], identity(registration))
            reports[label] = review(rows, label == "legacy", promotion_alpha=ALPHA)
        command = [
            "node", bundle / "browser-parity.mjs", bundle, count, bundle / "released" / f"{count}.json",
            exported, str(finalist["policy"] != "shipped").lower(), "true",
        ]
        import json
        from_parity = json.loads(subprocess.check_output(command, timeout=600))
        report = {"comparisons": reports, "browser": from_parity, "sha256": finalist["sha256"],
                  "qualified": (not pilot and exported.stat().st_size <= MAX_ASSET_BYTES and
                                from_parity["withinBudget"] and all(r["qualified"] for r in reports.values()))}
        save(path, report)
        outcomes[count] = report
    return outcomes
