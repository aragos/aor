"""Compile an isolated referee adapter and run the eight predeclared development deals."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError("Referee adapter expected exactly one site matching " + old)
    return source.replace(old, new)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    ap.add_argument("--build-only", action="store_true")
    args = ap.parse_args()
    here = Path(__file__).resolve().parent
    runner = here.parent
    repo = runner.parents[1]
    primary = repo / ".aor-training/four-player-classes"
    lib = repo.parent / "agent-strategy-lab/server/build/install/server/lib"
    model = repo / "web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"
    out = args.output.resolve()
    classes = out / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    classpath = f"{classes}:{primary}:{lib}/*"
    original = runner / "FourPlayerArena.java"
    source = original.read_text().replace("FourPlayerArena", "SupplementalArena").replace("FourPlayerPlan", "AdvanceReservePlan")
    source = replace_once(source, "plans[seat].choose(work.view(), work.observation(), hard)",
                          'plans[seat].choose(decision.equals("buy-tokens") ? state.viewForPlayer(actor) : work.view(), work.observation(), hard)')
    source = replace_once(source, "var scores = ScoreView.", "plans[focal].finish(history.state.viewForPlayer(PLAYERS.get(focal).getId()), PLAYERS.get(focal).getId());\n        var scores = ScoreView.")
    adapted = out / "SupplementalArena.java"
    adapted.write_text(source)
    policy = here / "AdvanceReservePlan.java"
    subprocess.run(["javac", "--release", "21", "-cp", classpath, "-d", str(classes), str(adapted), str(policy)], check=True)
    artifacts = [policy, original, adapted, model, here / "PILOT.md", Path(__file__).resolve(),
                 *sorted(classes.glob("*.class")), *sorted(primary.glob("*.class")), *sorted(lib.glob("*.jar"))]
    manifest = {str(p): sha(p) for p in artifacts}
    path = out / "manifest.json"
    if path.exists() and json.loads(path.read_text()) != manifest:
        raise RuntimeError("Frozen inputs changed. Use a new output directory and independent deal bank.")
    path.write_text(json.dumps(manifest, indent=2))
    if args.build_only:
        return
    results = out / "results.jsonl"
    if results.exists():
        raise RuntimeError("Expected fresh results path")
    cmd = ["java", "-Xms64m", "-Xmx512m", "-XX:+UseSerialGC", "-XX:ActiveProcessorCount=1",
           "-cp", classpath, "SupplementalArena", str(model)]
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        with results.open("x") as output:
            for deal in range(8):
                for bids, follow in ((False, False), (True, False), (False, True), (True, True)):
                    request = dict(seed=81101 + deal, seat=deal % 4,
                                   map="european" if deal & 1 else "standard", drawThree=bool(deal & 2),
                                   configuration="reserve-retain-v1", bids=bids, follow=follow, trace=True)
                    start = time.monotonic()
                    process.stdin.write(json.dumps(request) + "\n")
                    process.stdin.flush()
                    receipt = json.loads(process.stdout.readline())
                    receipt["elapsedSeconds"] = time.monotonic() - start
                    if not receipt.get("replayVerified"):
                        raise RuntimeError("Terminal replay not verified")
                    receipt.pop("replay")
                    # Retain selected policy's actions only at intervention sites.
                    receipt["changedMoves"] = [
                        dict(turn=batch["turn"], decision=batch["decision"], hard=move["hard"], selected=move["selected"])
                        for batch in receipt.pop("trace") for move in batch["moves"]
                        if move["seat"] == request["seat"] and move["hard"] != move["selected"]
                    ]
                    print(json.dumps(receipt), file=output, flush=True)
    finally:
        process.stdin.close()
        process.wait()
    if process.returncode:
        raise RuntimeError("Supplemental referee returned " + str(process.returncode))


if __name__ == "__main__":
    main()
