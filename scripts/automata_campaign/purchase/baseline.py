"""Run hosted/JVM/JS checks, plus an exact reference game from the four-player campaign."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from protocol import ORIGINAL

CAMPAIGN = Path(__file__).resolve().parents[1]
ROOT = CAMPAIGN.parents[1]
VERIFY = CAMPAIGN / "arena_parity"


def baseline(out, jdk):
    assets = ROOT / "web/public"
    library = ROOT / "server/build/install/server/lib"
    js = ROOT / "ai/build/dist/js/productionLibrary/aor-ai.mjs"
    candidate = ROOT / "ai/build/libs/ai-jvm.jar"
    subprocess.run([sys.executable, "-B", VERIFY / "check.py", "--jdk", jdk,
                    "--release-lib", library, "--release-js", js, "--candidate-jar", candidate,
                    "--output", out], check=True)
    classes = out / "reference"
    source = CAMPAIGN / "arena"
    subprocess.run([jdk / "bin/javac", "-proc:none", "--release", "21", "-cp", f"{library}/*",
                    "-d", classes, *sorted(source.glob("*.java")), VERIFY / "ArenaParity.java"],
                   check=True)
    java = [jdk / "bin/java", "-Xmx640m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
            "-cp", f"{classes}:{library}/*"]
    job = dict(ORIGINAL, count=4, rebuiltMarkerBonus="exclude", seat=1, seed=690717130004,
               trace=True, adopters=list(range(4)))
    replay = subprocess.check_output([*java, "CampaignArena", assets / "assets/automata"],
                                     input=json.dumps(job).encode() + b"\n")
    packets = subprocess.check_output([*java, "ArenaParity", assets / "assets/automata", candidate],
                                      input=replay)
    subprocess.run(["node", VERIFY / "verify.mjs", js, assets, out / "four-parity.json",
                    out / "hardCheckpoints.mts"], input=packets, check=True)
    result = json.loads(replay)
    parity = json.loads((out / "four-parity.json").read_bytes())
    if (parity["mismatches"] or not result["replayVerified"] or not result["physicalInventoryVerified"]
            or parity["terminals"][0]["digest"] != result["commandDigest"]
            or parity["byVersion"]["4/aor-hard-2026-12-07-1"]["active"] != result["steps"]
            or not sum(result["changedBids"])):
        raise ValueError("Reference deal must exercise the hosted market-bid policy exactly")
    (out / "four.json").write_text(json.dumps(dict(request=job, digest=result["commandDigest"],
        discussion=result["discussionDigest"], win=result["winShare"]), indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "build/purchase-reference")
    args = parser.parse_args()
    baseline(args.output.resolve(), args.jdk.resolve())
