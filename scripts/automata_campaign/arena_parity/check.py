#!/usr/bin/env python3
"""Reproduce hosted, browser and Kotlin differential checks from a pinned release and candidate JAR."""
import argparse
from collections import Counter
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[2]
WRAPPER = HERE.parent / "arena.sh"
ASSETS = CHECKOUT / "web" / "public" / "assets" / "automata"
VERSIONS = {3: "aor-hard-2026-12-02-1", 4: "aor-hard-2026-12-02-1",
            5: "aor-hard-2026-11-30-1", 6: "aor-hard-2026-12-01-1"}


def write_requests(path, rows):
    with path.open("w") as handle:
        for row in rows:
            handle.write(json.dumps(row, separators=(",", ":")) + "\n")


def read_rows(path):
    with path.open() as handle:
        return [json.loads(line) for line in handle]


def checksum(path):
    with path.open("rb") as handle:
        digest = hashlib.sha256()
        for chunk in iter(lambda: handle.read(1048576), b""):
            digest.update(chunk)
        return digest.hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", CHECKOUT, *args])


def checkout_manifest(lib, js, output):
    revision = git("rev-parse", "HEAD").decode().strip()
    if git("status", "--porcelain", "--untracked-files=all", "--", "core/src", "ai/src", "server/src/main", "web/src/ai"):
        raise ValueError("Commit the production sources before creating a release build manifest.")
    for project, name in (("server", "server-1.0.0.jar"), ("core", "core-jvm.jar"), ("ai", "ai-jvm.jar")):
        if checksum(CHECKOUT / project / "build/libs" / name) != checksum(lib / name):
            raise ValueError(f"Installed {name} differs from this checkout's Gradle output.")
    built_js = CHECKOUT / "ai/build/dist/js/productionLibrary"
    js_hashes = {p.name: checksum(p) for p in sorted(js.parent.glob("*.mjs"))}
    if js_hashes != {p.name: checksum(p) for p in sorted(built_js.glob("*.mjs"))}:
        raise ValueError("Supplied JavaScript modules differ from this checkout's production build.")
    resource = "automata/market-bids-2026-12-07.json"
    with zipfile.ZipFile(lib / "server-1.0.0.jar") as archive:
        if archive.read(resource) != git("show", f"{revision}:server/src/main/resources/{resource}"):
            raise ValueError("Installed setup qualification mask differs from the recorded revision.")
    manifest = {"release": revision, "libraries": {p.name: checksum(p) for p in sorted(lib.glob("*.jar"))},
                "javascript": js_hashes, "provenance": "Clean production sources and matching installed Gradle artifacts"}
    path = output / "checkout-manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    return path


def collect_summary(output, manifest_inputs, release):
    names = ["default-parity.json", "european-parity.json", "public-parity.json"]
    summaries = [json.loads((output / name).read_text()) for name in names]
    each_count = {}
    for count, version in VERSIONS.items():
        counts = Counter()
        for summary in summaries:
            counts.update(summary["byCount"][str(count)])
        assert counts["hostedDecisions"] > 0 and counts["changedMappings"] > 0 and counts["negotiationDecisions"] > 0
        each_count[count] = {**counts, "legacyVersion": version}
    for partial in summaries[:2]:
        assert {row["count"] for row in partial["terminals"]} == set(VERSIONS)
        assert all(row["cards"] == 64 and row["piecesPerSeat"] == 36 for row in partial["terminals"])
    openings = summaries[2]["openings"]
    fields = ("count", "map", "drawThree", "deckModification", "initialCard", "immediateMasterArtDiscard",
              "rebuiltMarkerBonus")
    def settings(rows):
        return {tuple(row[key] for key in fields) for row in rows}
    playable = settings(read_rows(output / "public-fixtures.jsonl"))
    assert len(openings) == len(playable) and settings(openings) == playable
    mask = "server/src/main/resources/automata/market-bids-2026-12-07.json"
    qualified = json.loads(git("show", f"{release}:{mask}")) if git("ls-tree", "--name-only", release, "--", mask) else []
    matched = [row for row in openings if row["activeVersion"] == "aor-hard-2026-12-07-1"]
    if settings(qualified).intersection(playable) != settings(matched):
        raise ValueError("Hosted controller selection disagrees with the precise release setup mask.")
    if git("ls-tree", "--name-only", release, "--", "server/src/main/kotlin/dev/aragos/aor/CardSurplusQualification.kt"):
        assert summaries[1]["byVersion"]["6/aor-hard-2026-12-11-1"]["responseChanges"] > 0
    assert all(s["mismatches"] == 0 for s in summaries)
    totals = {key: sum(row[key] for row in each_count.values())
              for key in ("decisions", "hostedDecisions", "allLegalBidCommands", "changedMappings", "replyOverrides",
                          "negotiationDecisions", "agreementWrites", "promisedPlays")}
    assert totals["agreementWrites"] > 0 and totals["promisedPlays"] > 0
    result = {"passed": True, "mismatches": 0, "publicSetups": len(openings), "byCount": each_count,
              "activeSettings": dict(Counter(f"{row['count']}/{row['activeVersion']}" for row in openings)),
              "byStoredVersion": {version: dict(sum((Counter(s.get("byVersion",{}).get(version,{})) for s in summaries), Counter()))
                                  for version in sorted({key for s in summaries for key in s.get("byVersion",{})})},
              "terminalGames": sum(len(s["terminals"]) for s in summaries),
              "decisionTypes": sorted({key for s in summaries for key in s["events"]}), **totals,
              "sha256": {str(p): checksum(p) for p in manifest_inputs},
              "evidence": {name: checksum(output/name) for name in names},
              "releaseBase": release, "fixtures": {"seedBase": 690717123000,
              "universeBase": 690717127000, "terminalMaps": ["standard", "european"]}}
    target = output / "parity.json"
    temporary = target.with_suffix(".pending")
    temporary.write_text(json.dumps(result, indent=2) + "\n")
    temporary.replace(target)
    return result


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--release-lib", required=True, type=Path)
    args.add_argument("--release-manifest", type=Path,
                      help="Historical release SHA and JAR hashes. Default verifies this checkout’s Gradle products.")
    args.add_argument("--release-js", required=True, type=Path)
    args.add_argument("--candidate-jar", required=True, type=Path)
    args.add_argument("--output", required=True, type=Path)
    args.add_argument("--jdk", type=Path, help="JDK 21 home. Defaults to AOR_JDK, JAVA_HOME, then PATH.")
    options = args.parse_args()
    lib, js, candidate, output = (getattr(options, field).resolve() for field in
                                  ("release_lib", "release_js", "candidate_jar", "output"))
    output.mkdir(parents=True, exist_ok=True)
    jdk = options.jdk or os.environ.get("AOR_JDK") or os.environ.get("JAVA_HOME")
    java = str(Path(jdk) / "bin" / "java") if jdk else "java"
    javac = str(Path(jdk) / "bin" / "javac") if jdk else "javac"
    manifest = options.release_manifest or checkout_manifest(lib, js, output)
    expected = json.loads(manifest.read_text())
    release = expected["release"]
    if not re.fullmatch(r"[0-9a-f]{40}", release):
        raise ValueError("Frozen release manifest must record an exact Git SHA.")
    def libraries():
        return {p.name: checksum(p) for p in sorted(lib.glob("*.jar"))}
    if not expected.get("libraries") or expected["libraries"] != libraries():
        raise ValueError("Installed release libraries disagree with the independent manifest.")
    if "javascript" in expected and expected["javascript"] != {p.name: checksum(p) for p in sorted(js.parent.glob("*.mjs"))}:
        raise ValueError("JavaScript bundle differs from the frozen release manifest.")
    # Resolve the browser's immutable version-to-model mapping from the attested commit, including
    # when an outgoing release is being tested from a newer campaign tools worktree.
    registry = output / "hardCheckpoints.mts"
    registry.write_bytes(git("show", f"{release}:web/src/ai/hardCheckpoints.ts"))
    inputs = [registry,*sorted((HERE.parent / "arena").glob("*.java")), WRAPPER, *sorted(HERE.glob("*.java")),
              HERE / "verify.mjs", Path(__file__).resolve(), *sorted(js.parent.glob("*.mjs")),
              *(lib / name for name in ("ai-jvm.jar", "core-jvm.jar", "server-1.0.0.jar")), candidate]
    with tempfile.TemporaryDirectory(prefix="aor-arena-validation-") as tmp:
        classes = Path(tmp)
        env = dict(os.environ, AOR_SERVER_LIB=str(lib), AOR_ARENA_CLASSES=str(classes))
        if jdk:
            env["AOR_JDK"] = str(jdk)
        subprocess.run([WRAPPER, "build"], env=env, check=True)
        cp = f"{classes}{os.pathsep}{lib}/*"
        subprocess.run([javac, "-proc:none", "--release", "21", "-cp", cp, "-d", classes,
                        HERE / "ArenaParity.java"], check=True)
        universe = [json.loads(line) for line in
                    subprocess.check_output([WRAPPER, "inventory"], env=env, text=True).splitlines()]
        assert len(universe) == 256
        rows = [dict(spec, seed=690717127000 + 2*i, seat=i % spec["count"], adopters=[])
                for i, spec in enumerate(universe) if spec.pop("supported")]
        write_requests(output / "public-fixtures.jsonl", rows)
        for name in ("default", "european", "public"):
            if name == "public":
                source = output / "public-fixtures.jsonl"
            else:
                european = name == "european"
                jobs = [dict(seed=690717123000 + (100 if european else 0) + n, count=n,
                             seat=n-1 if european else 0, adopters=[0,n-1] if european else [0],
                             map="european" if european else "standard", drawThree=european,
                             deckModification=european, immediateMasterArtDiscard=european,
                             initialCard=next(kind for kind in ("commodity-only", "no-events", "any")
                                              if any(r["count"] == n and r["drawThree"] and r["deckModification"]
                                                     and r["initialCard"] == kind for r in rows)) if european else "any",
                             rebuiltMarkerBonus="exclude", trace=True) for n in VERSIONS]
                if european:
                    jobs.append(dict(seed=279133014169373, count=6, seat=0, adopters=[],
                                     map="european", drawThree=False, deckModification=False,
                                     immediateMasterArtDiscard=False, initialCard="any",
                                     rebuiltMarkerBonus="exclude", trace=True))
                request = classes / "requests.jsonl"
                write_requests(request, jobs)
                source = output / f"{name}-replays.jsonl"
                with request.open() as stdin, source.open("w") as stdout:
                    subprocess.run([WRAPPER, "run"], env=env, stdin=stdin, stdout=stdout, check=True)
                assert all(x["physicalInventoryVerified"] and x["replayVerified"] for x in read_rows(source))
            temporary = output / f"{name}-parity.pending"
            with source.open() as stdin, subprocess.Popen(
                [java, "-Xmx640m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
                 "-cp", cp, "ArenaParity", ASSETS, candidate], stdin=stdin, stdout=subprocess.PIPE,
            ) as process:
                subprocess.run(["node", HERE / "verify.mjs", js, CHECKOUT / "web/public", temporary, registry],
                               stdin=process.stdout, check=True)
                if process.wait():
                    raise RuntimeError("Fixture projection or candidate differential failed.")
            temporary.replace(output / f"{name}-parity.json")
        summary = collect_summary(output, inputs, release)
        hashes = libraries()
        if hashes != expected["libraries"]:
            raise RuntimeError("Release distribution changed during parity validation.")
        attestation = {"release": release, "paritySha256": checksum(output / "parity.json"),
                       "libraries": hashes, "manifestSha256": checksum(manifest)}
        pending = output / "attestation.pending"
        pending.write_text(json.dumps(attestation, indent=2) + "\n")
        pending.replace(output / "attestation.json")
        print(json.dumps({k: v for k, v in summary.items() if k not in {"sha256", "evidence", "byCount"}}))


if __name__ == "__main__":
    main()
