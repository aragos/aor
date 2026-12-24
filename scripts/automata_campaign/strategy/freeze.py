"""Freeze an offline strategy campaign or a separately marked infrastructure rehearsal."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PURCHASE = HERE.parent / "purchase"
sys.path.insert(0, str(PURCHASE))

import pilot
import prepare
import protocol
import qualification
import study_design as design
from pilot import digest, read, save

if __package__:
    from . import design as strategy_design, streams
else:
    import design as strategy_design
    import streams


def verified(root):
    config = pilot.check(root)
    receipt = read(root / "verified.json")
    sha = digest(root / "manifest.json")
    if receipt["manifest"] != sha or not receipt["machines"]:
        raise ValueError(f"Expected verified manifest and worker identity at {root}")
    return config, receipt


def compatible(study, runtime, cells):
    """Allow unrelated release changes only with identical controller and reference inputs."""
    if cells != study["cells"]:
        raise ValueError("The setup inventory or incumbent routing changed")
    for name, sha in study["hashes"].items():
        if (name.startswith(("runtime/assets/", "runtime/lib/"))
                or name in ("runtime/source/PurchaseOptions.java", "runtime/source/PurchasePilot.java",
                            "runtime/source/FourPlayerPlan.java", "runtime/source/ReleasedHard.java",
                            "runtime/four.json", "runtime/routed.json", "runtime/purchase-v1.json")):
            if digest(runtime.parent / name) != sha:
                raise ValueError(f"Study reference changed for {name}")


def study_streams(config):
    """Include every possible assignment independent of the prior final selection."""
    inventory = config["cells"]
    sizes = {key: size for groups in design.first_banks(inventory).values()
             for key, size in groups.items()}
    for count, n in Counter(row["count"] for row in inventory).items():
        for length in range(1, n + 1):
            for group, size in design.finals({count: range(length)}).items():
                sizes[group] = max(size, sizes.get(group, 0))
    if sum(sizes.values()) != config["audit"]["streams"]:
        raise ValueError("The earlier study's stream allocation cannot be reproduced")
    for group, size in sizes.items():
        for idx in range(size):
            yield design.seed(config["namespace"], group, idx)


def excluded_seeds(pilot_dir, study_dir, study):
    yield from prepare.pilot_streams(pilot_dir)
    # Pilot verification uses separate B seeds outside the training and tuning banks.
    original = read(pilot_dir / "manifest.json")
    for i in range(8):
        req = protocol.request(original, "B", "verification", i)
        yield req["seed"]
        yield req["sampleSeed"]
        yield from req["futures"]
    yield from study_streams(study)
    runtime = study_dir / "runtime"
    for fixture in read(runtime / "routed.json"):
        yield fixture["request"]["seed"]
    yield read(runtime / "four.json")["request"]["seed"]
    parity = read(runtime / "parity.json")["fixtures"]
    yield from range(parity["seedBase"], parity["seedBase"] + 200)
    yield from range(parity["universeBase"], parity["universeBase"] + 512)
    yield from range(0x425257000000, 0x425257000040)  # Browser benchmark.
    yield from range(58100, 58108)  # Planner regression games.
    yield from range(92017, 92025)  # Option regression games.


def passed_cells(rows, selected):
    """Reapply the unrounded four-roster decision, separate from the transfer claim."""
    groups = defaultdict(lambda: defaultdict(qualification._Bank))
    for row in rows:
        groups[row["count"]][row["roster"]].add(
            row, qualification._difference(row["result"]["arms"]))
    if set(groups) != {n for n, cells in selected.items() if cells}:
        raise ValueError("Final evidence does not cover the locked player counts")
    passed = []
    for count, banks in groups.items():
        tests = qualification._final_tests(banks, set(selected[count]))
        if all(qualification._passes(roster, tests[roster]) for roster in design.ROSTERS):
            passed.extend(selected[count])
    return sorted(passed)


class _Receipts:
    """Use only the prior ledger's decoder. Its constructor also creates writable tables."""
    records = pilot.Ledger.records

    def __init__(self, db, manifest, plan):
        self.db = db
        if db.execute("SELECT manifest FROM run").fetchall() != [(manifest,)]:
            raise ValueError("The prior ledger belongs to a different study")
        actual = db.execute("""SELECT stage,cohort,count(*),count(DISTINCT idx),min(idx),max(idx)
            FROM attempts WHERE finished IS NOT NULL GROUP BY stage,cohort""")
        expected = {(s, g, n, n, 0, n - 1) for s, bank in plan.items() for g, n in bank.items()}
        if set(actual) != expected:
            raise ValueError("Prior study ledger is missing or repeating completed deals")


def prior_eligible(root, study, manifest):
    """Only called for a full run. Never inspect unfinished risk or final banks."""
    if not (root / "finished").is_file() or (root / "stopped").exists():
        raise ValueError("Wait for successful completion of the purchase study or use --smoke")
    status = read(root / "status.json")
    if (status["state"] != "complete" or status["charged"] > design.LIMIT
            or status["lastReceipt"] > status["deadline"]):
        raise ValueError("A stopped, over-budget or incomplete study cannot authorize a campaign")
    selection = read(root / "selection.json")
    cells = study["cells"]
    selected = design.by_count(cells, selection["eligible"])
    plan = dict(design.first_banks(cells), final=design.finals(selected))
    if (selection["manifest"] != manifest or selection["sizes"] != plan["final"]
            or status["plan"] != plan):
        raise ValueError("Study selection and completed comparison sizes disagree")
    config = dict(study, selected=selected, all=design.by_count(cells, range(len(cells))))
    uri = (root / "ledger.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        ledger = _Receipts(db, manifest, plan)
        if qualification.select(lambda: design.rows(ledger, config, "risk")) != selection["eligible"]:
            raise ValueError("The prior selection differs from its risk evidence")
        if qualification.report(lambda: design.rows(ledger, config)) != (root / "report.md").read_text():
            raise ValueError("The prior report differs from its evidence")
        return passed_cells(design.rows(ledger, config, "final"), selected)


# The December study predates worker framing recovery. Its verified, immutable coordinator
# has the same SQLite record format. No other historical coordinator is interchangeable.
DECEMBER_COORDINATOR = "52196af0a1e1be0775de61f31bd0229d14eb9b798ac57e5d85dd2ab6e1662b1e"


def check_protocol(study):
    for script in ("qualification.py", "study_design.py", "pilot.py"):
        allowed = {digest(PURCHASE / script)}
        if script == "pilot.py":
            allowed.add(DECEMBER_COORDINATOR)
        if study["hashes"][f"runtime/{script}"] not in allowed:
            raise ValueError(f"The prior qualification protocol changed in {script}")


def freeze(out, jdk, evidence, pilot_dir, study_dir, smoke=False, leads=(), previous=()):
    if out.exists():
        raise FileExistsError(f"Use a new campaign directory instead of {out}")
    original, pilot_check = verified(pilot_dir)
    study, check = verified(study_dir)
    if (study["pilotSha256"] != design.PILOT_SHA or check["audit"] != study["audit"]
            or original["hashes"]["runtime/protocol.py"] != digest(PURCHASE / "protocol.py")):
        raise ValueError("The pilot reference or recorded verification differs")
    check_protocol(study)
    eligible = [] if smoke else prior_eligible(study_dir, study, check["manifest"])
    prior = read(study_dir / "runtime/checkout-manifest.json")
    current = read(evidence / "checkout-manifest.json")
    if any(prior[key] != current[key] for key in ("libraries", "javascript")):
        raise ValueError("Repeat compatibility evaluation for changed release artifacts")
    # The allocation is fixed before dispatch. Never open a previous campaign's ledger.
    reservations = {}
    for directory in previous:
        manifest = directory / "manifest.json"
        fingerprint = digest(manifest)
        if read(directory / "verified.json")["manifest"] != fingerprint:
            raise ValueError("Expected a verified previous strategy campaign manifest")
        reservations[fingerprint] = read(manifest)["streams"]
    allocation = streams.allocate(excluded_seeds(pilot_dir, study_dir, study), reservations.values())

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as work:
        root = Path(work) / "run"
        prepare.prepare(root, jdk, evidence, pilot_dir)
        config = read(root / "manifest.json")
        runtime = root / "runtime"
        compatible(study, runtime, config["cells"])
        for folder in (PURCHASE, HERE):
            for source in folder.glob("*.py"):
                if not source.name.startswith("test_"):
                    shutil.copy2(source, runtime / source.name)
        # Only synthetic runtime inputs and aggregate provenance travel to the worker.
        config.update(previous=sorted(reservations), smoke=smoke, leads=sorted(set(leads)), priorEligible=eligible,
                      pilot=pilot_check["manifest"], study=check["manifest"], streams=allocation,
                      reference=check["checks"][:len(read(runtime / "routed.json"))])
        config.pop("audit")  # This belongs to the preparation helper's earlier design.
        config["hashes"] = {str(path.relative_to(root)): digest(path)
                            for path in runtime.rglob("*") if path.is_file()}
        save(root / "manifest.json", config)
        root.rename(out)
    print(f"Frozen {'rehearsal' if smoke else 'campaign'} in {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--previous", type=Path, action="append", default=[],
                        help="Exclude all reserved deals of a previous strategy campaign (repeatable)")
    parser.add_argument("--lead", choices=(*strategy_design.MARKET_FAMILIES, *strategy_design.CARD_FAMILIES),
                        action="append", default=[])
    args = parser.parse_args()
    freeze(args.out.resolve(), args.jdk.resolve(), args.evidence.resolve(), args.pilot.resolve(),
           args.study.resolve(), args.smoke, args.lead, args.previous)


if __name__ == "__main__":
    os.umask(0o077)
    main()
