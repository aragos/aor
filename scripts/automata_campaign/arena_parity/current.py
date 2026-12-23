"""Differential release check before freezing a fresh paired qualification."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

from check import checkout_manifest, checksum, git, read_rows, write_requests, CHECKOUT, ASSETS, HERE

ROOT = CHECKOUT / "build/strategy-reference"
REF = ROOT / "reference"
LIB = CHECKOUT / "server/build/install/server/lib"
JS = CHECKOUT / "ai/build/dist/js/productionLibrary/aor-ai.mjs"
ARENA = HERE.parent / "arena"
JAVA = ["java", "-Xmx768m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
        "-cp", f"{REF}:{LIB}/*"]
START = 0x535452000000


def check(prior):
    ROOT.mkdir(parents=True, exist_ok=True)
    result = json.loads(checkout_manifest(LIB, JS, ROOT).read_bytes())
    sources = sorted(ARENA.glob("*.java"))
    result["sources"] = {path.name: checksum(path) for path in sources}
    result["verifier"] = {path.name: checksum(path) for path in
                          (HERE / "CurrentParity.java", HERE / "verify.mjs", Path(__file__))}
    subprocess.run(["javac", "-proc:none", "--release", "21", "-cp", f"{LIB}/*",
                    "-d", REF, *sources, HERE / "CurrentParity.java"], check=True)

    locked = json.loads((prior / "review.json").read_bytes())
    original = json.loads((prior / "manifest.json").read_bytes())
    assert locked["manifest"] == checksum(prior / "manifest.json")
    cells = [dict(cell, rebuiltMarkerBonus="include", seed=START+i, seat=i % cell["count"])
             for i, cell in enumerate(original["cells"])]
    result["seeds"] = [cell["seed"] for cell in cells]
    universe = [json.loads(raw) for raw in subprocess.check_output(
        [*JAVA, "CampaignArena", "inventory"]).splitlines()]
    rows = [spec for spec in universe if spec.pop("supported")]
    assert len(cells) == len(rows) == 228
    def inventory(data):
        return sorted(tuple(cell[key] for key in sorted(rows[0])) for cell in data)
    assert inventory(rows) == inventory(cells)
    qualification = json.loads(git("show", "HEAD:server/src/main/resources/automata/advance-purchases-2026-12-19.json"))
    active = {}
    contexts = {}
    for i, cell in enumerate(cells):
        purchases = any(all(cell[k] == v for k, v in row.items() if k != "rebuiltMarkerBonus")
                        for row in qualification)
        assert (i in locked["priorEligible"]) == purchases
        version = "aor-hard-2026-12-19-1" if purchases else cell["activeVersion"]
        active[cell["seed"]] = version
        count = cell["count"]
        contexts.setdefault((count, cell["activeVersion"], version), i)
    assert len(contexts) == 10

    trials = []
    for i in sorted(contexts.values()):
        cell = cells[i]
        spec = locked["controller"]["byCount"][str(cell["count"])]
        trials.append(dict(cell, trace=True, model=locked["pilotWeights"], roster="incumbent",
                           arms={"hard": {"purchase": "hard", "policies": {}}, "candidate": spec}))
    write_requests(ROOT / "fixtures.jsonl", trials)
    with (ROOT / "fixtures.jsonl").open() as inp, (ROOT / "games.jsonl").open("w") as out:
        subprocess.run([*JAVA, "StrategyArena", ASSETS], stdin=inp, stdout=out, check=True)
    games = read_rows(ROOT / "games.jsonl")
    assert len(games) == len(trials)
    traces = []
    decisions = []
    for trial, game in zip(trials, games):
        hard = game["arms"]["hard"]
        challenger = game["arms"]["candidate"]
        assert trial["seed"] == game["seed"] and hard["digest"] != challenger["digest"]
        assert hard["trace"]["initialDealDigest"] == challenger["trace"]["initialDealDigest"]
        for arm in (hard, challenger):
            assert arm["trace"]["replayVerified"] and arm["trace"]["physicalInventoryVerified"]
            assert arm["trace"]["rebuiltMarkerBonus"] == "include"
        traces.append(hard["trace"])
        purchases = active[game["seed"]] == "aor-hard-2026-12-19-1"
        assert (hard["switches"] > 0) == purchases
        decisions.append(dict(seed=game["seed"], count=trial["count"], version=active[game["seed"]],
                              incumbentPurchases=hard["switches"], challengerChanges=challenger["switches"],
                              current=hard["digest"], candidate=challenger["digest"]))

    write_requests(ROOT / "hosted.jsonl", [*traces, *cells])
    registry = ROOT / "hardCheckpoints.mts"
    registry.write_bytes(git("show", "HEAD:web/src/ai/hardCheckpoints.ts"))
    with (ROOT / "hosted.jsonl").open() as inp:
        with subprocess.Popen([*JAVA, "CurrentParity", ASSETS], stdin=inp, stdout=subprocess.PIPE) as hosted:
            subprocess.run(["node", HERE / "verify.mjs", JS, ASSETS.parents[1],
                            ROOT / "browser.json", registry], stdin=hosted.stdout, check=True)
            if hosted.wait():
                raise RuntimeError("Hosted reference check failed.")
    browser = json.loads((ROOT / "browser.json").read_bytes())
    assert browser["mismatches"] == 0
    assert len(browser["openings"]) == len(cells)
    assert {row["seed"]: row["activeVersion"] for row in browser["openings"]} == active
    assert [row["digest"] for row in browser["terminals"]] == [x["commandDigest"] for x in traces]
    counts = Counter()
    for stats in browser["byCount"].values():
        counts.update(stats)
    assert counts["agreementWrites"] > 0 and counts["promisedPlays"] > 0
    result.update(passed=True, setups=len(cells), versions=dict(Counter(active.values())),
                  decisions=decisions, byCount=browser["byCount"], browser=checksum(ROOT / "browser.json"))
    tmp = ROOT / "parity.pending"
    tmp.write_text(json.dumps(result, indent=2) + "\n")
    tmp.replace(ROOT / "parity.json")
    print(result["release"], len(cells), len(trials), counts)


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
