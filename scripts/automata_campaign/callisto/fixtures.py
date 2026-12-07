#!/usr/bin/env python3
"""Verify full local and remote game replays without assigning any global qualification jobs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import shlex

from stage import digest, ssh_host


def requests():
    for count in range(3, 7):
        for adopting in (False, True):
            focal = (count + int(adopting) + 1) % count
            setup = dict(seed=7803090700000 + count*100 + int(adopting), count=count, seat=focal,
                         map="european" if adopting else "standard", drawThree=adopting,
                         deckModification=adopting, immediateMasterArtDiscard=adopting,
                         initialCard=("commodity-only" if count < 6 else "no-events") if adopting else "any",
                         rebuiltMarkerBonus="exclude", trace=True)
            rivals = [seat for seat in range(count) if adopting and seat != focal]
            for candidate in (False, True):
                yield dict(setup, adopters=sorted(rivals + ([focal] if candidate else [])))


def read(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("run_dir", type=Path)
    args.add_argument("--verify-existing", action="store_true", help="Validate receipts already generated on both hosts.")
    args.add_argument("--host", type=ssh_host, help="SSH host alias or user@host for generating remote fixtures.")
    options = args.parse_args()
    if not options.verify_existing and not options.host:
        args.error("Generating remote fixtures requires --host")
    root = options.run_dir.resolve()
    evidence = root / "callisto"
    installed = json.loads((evidence / "installed.json").read_text())
    if digest(root / "manifest.json") != installed["manifestSha256"]:
        raise ValueError("Remote manifest differs from this qualification")
    request_path = evidence / "fixture-requests.jsonl"
    inputs = list(requests())
    if not options.verify_existing:
        request_path.write_text("".join(json.dumps(row)+"\n" for row in inputs))
        java = json.loads((root / "manifest.json").read_text())["java"]
        commands = {"local": [java, "-Xms64m", "-Xmx600m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
                              "-cp", f"{root}/runtime/classes:{root}/runtime/lib/*", "CampaignArena", root / "runtime/assets"],
                    "remote": ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=20",
                               "-o", "ServerAliveCountMax=3", "--", options.host, shlex.quote(installed["worker"])]}
        for host, command in commands.items():
            with request_path.open() as stdin, (evidence / f"{host}-fixtures.jsonl").open("w") as stdout:
                subprocess.run(command, stdin=stdin, stdout=stdout, check=True)
    if read(request_path) != inputs:
        raise ValueError("Fixture request identities differ from the registered cross-host cases")
    local = read(evidence / "local-fixtures.jsonl")
    remote = read(evidence / "remote-fixtures.jsonl")
    if not len(local) == len(remote) == len(inputs):
        raise ValueError("Incomplete cross-host fixture receipts")
    cases = []
    mix = Counter()
    for req, first, second in zip(inputs, local, remote):
        if first != second:
            fields = sorted(k for k in first.keys() | second.keys() if first.get(k) != second.get(k))
            raise ValueError(f"Cross-host receipt differs at count {req['count']}, seed {req['seed']}, fields {fields}")
        if not all(first.get(k) == v for k,v in req.items()) or not first["physicalInventoryVerified"] or not first["replayVerified"]:
            raise ValueError("A shared terminal receipt has wrong identity, inventory, or replay state")
        if first["stage"] != "FINISHED" or not first["replay"] or not first["batches"]:
            raise ValueError("Fixture did not record the full terminal command and chance trace")
        trace = hashlib.sha256("".join(line+"\n" for line in first["replay"]).encode()).hexdigest()
        if first["commandDigest"] != trace:
            raise ValueError("Canonical replay content differs from its receipt")
        adopting = any(i != req["seat"] for i in req["adopters"])
        candidate = req["seat"] in req["adopters"]
        mix[(req["count"],adopting,candidate)] += 1
        cases.append(dict(count=req["count"],seed=req["seed"],adopting=adopting,candidate=candidate,
                          steps=first["steps"],commandDigest=trace,changedBids=sum(first["changedBids"])))
    if len(mix) != 16 or set(mix.values()) != {1}:
        raise ValueError("Expected an incumbent and an adopting pair at every table size")
    summary = dict(passed=True, harness="entire decoded terminal receipt, every canonical command and chance line",
                   fixtures=len(cases), decisions=sum(row["steps"] for row in cases), cases=cases, mismatches=0,
                   remoteManifest=installed["manifestSha256"], archiveSha256=installed["archiveSha256"],
                   requestSha256=digest(request_path), worker=installed["worker"])
    (evidence / "cross-host-parity.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k != "cases"}))


if __name__ == "__main__":
    main()
