"""Check complete released games for each active count/controller pair after baseline.py."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from study_design import BASE, MARKET, SURPLUS, cells

CAMPAIGN = Path(__file__).resolve().parents[1]
ROOT = CAMPAIGN.parents[1]
ROUTES = set(BASE.items()) | {(4, MARKET), (6, MARKET), (6, SURPLUS)}


def fixtures(openings):
    """The arena's adopters receive market bids, independently of the research policy roster."""
    examples = {}
    for opening in sorted(cells(openings), key=lambda cell: cell["map"] != "standard"):
        key = opening["count"], opening["activeVersion"]
        examples.setdefault(key, opening)
    if set(examples) != ROUTES:
        raise ValueError(f"Unreviewed routing changes {set(examples) ^ ROUTES}")
    for index, key in enumerate(sorted(examples)):
        job = examples[key]
        version = job.pop("activeVersion")
        # The surplus witness changes a pass to a card purchase. Other seeds are fixture-only.
        seed = 279133014169373 if version == SURPLUS else 690717140000 + index
        yield version, dict(job, trace=True, seed=seed, seat=0)


def lines(rows):
    return b"".join(json.dumps(row, separators=(",", ":")).encode() + b"\n" for row in rows)


def verify(out: Path, jdk: Path):
    """Write digest fixtures only after JVM, hosted and JS decisions agree for every actor."""
    parity = json.loads((out / "parity.json").read_bytes())
    public = (out / "public-parity.json").read_bytes()
    if (not parity["passed"] or parity["mismatches"]
            or hashlib.sha256(public).hexdigest() != parity["evidence"]["public-parity.json"]):
        raise ValueError("Expected verified opening routes from baseline.py")
    cases = list(fixtures(json.loads(public)["openings"]))
    assets = ROOT / "web/public"
    library = ROOT / "server/build/install/server/lib"
    java = [jdk / "bin/java", "-Xmx640m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
            "-cp", f"{out / 'reference'}:{library}/*"]
    games = subprocess.check_output([*java, "CampaignArena", assets / "assets/automata"],
                                    input=lines(job for _, job in cases))
    traces = [json.loads(row) for row in games.splitlines()]
    if len(traces) != len(cases):
        raise ValueError("Expected one complete game per route")
    receipts = []
    for (version, job), trace in zip(cases, traces):
        if (any(trace[k] != v for k, v in job.items()) or not trace["replayVerified"]
                or not trace["physicalInventoryVerified"]):
            raise ValueError(f"Incomplete or different game for {job}")
        if bool(sum(trace["changedBids"])) != (version == MARKET):
            raise ValueError(f"Missing or unexpected market bid changes for {job}")
        if version == SURPLUS and not any(
                move["hard"] == "pass" and move["selected"] == "buy-card"
                for batch in trace["batches"] if batch["decision"] == "buy-card"
                for move in batch["moves"]):
            raise ValueError("The surplus fixture must exercise the pass override")
        trace["verifyRoute"] = version
        receipts.append(dict(request=dict(job, activeVersion=version), digest=trace["commandDigest"],
                             discussion=trace["discussionDigest"], win=trace["winShare"]))

    checks = out / "routed-parity.json"
    with subprocess.Popen([*java, "ArenaParity", assets / "assets/automata", ROOT / "ai/build/libs/ai-jvm.jar"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as arena:
        # Start the JS reader before sending traces so a full pipe cannot stall the projector.
        with subprocess.Popen(["node", CAMPAIGN / "arena_parity/verify.mjs",
                               ROOT / "ai/build/dist/js/productionLibrary/aor-ai.mjs",
                               assets, checks, out / "hardCheckpoints.mts"], stdin=arena.stdout) as browser:
            arena.stdout.close()
            with arena.stdin:
                arena.stdin.write(lines(traces))
            if arena.wait() or browser.wait():
                raise RuntimeError("Routed command verification failed")
    evidence = json.loads(checks.read_bytes())
    if evidence["mismatches"] or len(evidence["terminals"]) != len(cases):
        raise ValueError("Incomplete routed JS verification")
    for trace, terminal in zip(traces, evidence["terminals"]):
        key = f"{trace['count']}/{trace['verifyRoute']}"
        if (terminal["digest"] != trace["commandDigest"] or terminal["terminal"] != trace["seed"]
                or evidence["byVersion"][key]["active"] != trace["steps"]):
            raise ValueError(f"Unmatched routed evidence for {key}")
    pending = out / "routed.pending"
    pending.write_text(json.dumps(receipts, indent=2) + "\n")
    pending.replace(out / "routed.json")
    print(f"Verified {len(cases)} active Hard routes across {sum(t['steps'] for t in traces)} decisions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    verify(args.output.resolve(), args.jdk.resolve())
