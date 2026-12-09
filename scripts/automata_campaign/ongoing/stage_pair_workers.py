"""Install one frozen paired runtime on Callisto and require complete cross-host replay parity."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shlex
import subprocess

import model_review
import runtime

HERE = Path(__file__).resolve().parent


def stage(home, release, host, identity=None):
    pack, manifest = runtime.manifest(home, release, identity)
    directory = home / "remote-runtimes" / pack.name
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    # The qualification transport accepts only manifested ordinary files beneath runtime/.
    # This sentinel is staged beside, rather than inserted into, the immutable local pack.
    root = directory / "staging"
    frozen = root / "runtime"
    frozen.mkdir(parents=True, exist_ok=True)
    sums = {}
    for name, digest in manifest["files"].items():
        if not name.startswith(("classes/", "lib/", "assets/")):
            continue
        destination = frozen / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            os.link(pack / name, destination)
        sums["runtime/" + name] = digest
    sentinel = frozen / "paired-entry"
    sentinel.write_text("ResearchPair\n")
    sums["runtime/paired-entry"] = runtime.sha256(sentinel)
    (root / "manifest.json").write_text(json.dumps({"hashes": sums}, sort_keys=True) + "\n")
    subprocess.run(["python3", "-B", HERE.parent / "callisto/stage.py", root,
                    "--stage", "--host", host], check=True, timeout=180)
    installed = json.loads((root / "callisto/installed.json").read_text())
    policies = json.loads((pack / "setups.json").read_text())
    requests = {}
    with closing(model_review.connect_readonly(home)) as db:
        for row in db.execute(
            """SELECT t.id, p.rule, p.setup FROM trials t JOIN proposals p ON p.id=t.proposal
               WHERE t.release=? AND t.closed IS NOT NULL ORDER BY t.id DESC""", (release,)
        ):
            site = policies.get(row["setup"])
            if site is None:
                continue
            sample = db.execute(
                """SELECT receipt FROM pairs WHERE trial=? AND json_type(receipt,'$.first')='object'
                   ORDER BY idx LIMIT 1""", (row["id"],)
            ).fetchone()
            if sample:
                receipt = json.loads(sample[0])
                requests.setdefault(site["setup"]["count"], dict(
                    game=receipt["game"], version=site["version"], market=site["market"], rule=json.loads(row["rule"])
                ))
    for n in range(3, 7):
        if n not in requests:
            site = next(site for site in runtime.route_examples(policies) if site["setup"]["count"] == n)
            requests[n] = dict(game=dict(site["setup"], seat=0, seed=(14 << 44) + 99 * n),
                               rule={"family": "card-cash-reserve", "threshold": 30},
                               version=site["version"], market=site["market"])
    agreements = any(site.get("agreements") for site in policies.values())
    if agreements:
        smoke = json.loads((pack / "route-smoke.json").read_text())
        agreement = next((row for row in smoke if (row["first"] or {}).get("decision") == "agreement"), None)
        if agreement is None:
            raise ValueError("An agreement runtime needs a witnessed negotiation divergence.")
        requests["agreement"] = {key: agreement[key] for key in ("game", "rule", "version", "market")}
    raw = "".join(json.dumps(request) + "\n" for request in requests.values())
    local = [manifest["java"], "-Xmx600m", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-cp",
             f"{pack}/classes:{pack}/lib/*", "ResearchPair", str(pack / "assets")]
    remote = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=20",
              "--", host, shlex.quote(installed["worker"])]
    result = []
    for command in (local, remote):
        rows = subprocess.check_output(command, text=True, input=raw, timeout=600)
        result.append([json.loads(row) for row in rows.splitlines()])
    if len(result[0]) != len(requests) or result[0] != result[1]:
        raise ValueError("Mac and Callisto did not produce identical complete paired receipts.")
    if not any(row["first"] is not None for row in result[0]):
        raise ValueError("Cross-host parity must include a changed legal action.")
    if agreements and (result[0][-1]["first"] or {}).get("decision") != "agreement":
        raise ValueError("Cross-host parity must reproduce the witnessed negotiation divergence.")
    model_review.write_json(directory / "parity.json", {
        "runtime": pack.name, "host": host, "worker": installed["worker"], "receipts": result[0],
    })
    return directory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--release", required=True)
    parser.add_argument("--host", required=True)
    parser.add_argument("--runtime")
    args = parser.parse_args()
    print(stage(args.home.resolve(), args.release, args.host, args.runtime))
