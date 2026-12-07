"""Resume an existing qualification ledger with local and verified Callisto workers."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

from pool import engines


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checks(output, transport):
    """Match the scientific freeze to the remote installation and mirrored full-game fixtures."""
    manifest_path = output / "manifest.json"
    digest = sha(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    ledger_script = output / "market_bids.py"
    if sha(ledger_script) != manifest["hashes"]["market_bids.py"]:
        raise ValueError("The campaign scheduler differs from its frozen manifest")
    install = json.loads((transport / "installed.json").read_text())
    parity = json.loads((transport / "cross-host-parity.json").read_text())
    meta = json.loads((transport / "transport.json").read_text())
    if {digest, meta["manifestSha256"], install["manifestSha256"], parity["remoteManifest"]} != {digest}:
        raise ValueError("The remote simulator must match the local qualification manifest")
    if (len({meta["archiveSha256"],install["archiveSha256"],parity["archiveSha256"]}) != 1
            or install["verifiedFiles"] != len(manifest["hashes"])
            or parity["worker"] != install["worker"]
            or not parity["passed"] or parity["mismatches"] or parity["fixtures"] < 16):
        raise ValueError("The remote arena needs identical verified files and passing full-game parity")
    cases={(case["count"],case["adopting"],case["candidate"]) for case in parity["cases"]}
    if cases != {(n,r,a) for n in (3,4,5,6) for r in (False,True) for a in (False,True)}:
        raise ValueError("Whole-game parity must cover both treatments and opponent rosters for each count")
    return install["worker"], meta["maxWorkers"]


def bind_pool(frozen, local_workers, config):
    """Replace only worker construction; the frozen bank still owns every lease, retry and commit."""
    engine_type = frozen.Engine
    lanes = None
    def next_lane(local_command, log):
        nonlocal lanes
        if lanes is None:
            lanes = iter(engines(local_command, log, local_workers, config, engine_type=engine_type))
        return next(lanes)
    frozen.Engine = next_lane


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--host",required=True,help="Authorized SSH host for the verified worker")
    p.add_argument("--local-workers",type=int,default=8)
    p.add_argument("--remote-workers",type=int,default=10)
    p.add_argument("--check",action="store_true",help="Verify the freeze and parity without taking leases")
    args = p.parse_args()
    out = args.output.resolve()
    worker,capacity = checks(out,out/"callisto")
    if args.local_workers < 1 or not 0 <= args.remote_workers <= capacity:
        raise ValueError("Requested lanes exceed the verified worker allocation")
    spec = importlib.util.spec_from_file_location("frozen_market_bids",out/"market_bids.py")
    frozen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frozen)
    if args.check:
        frozen.check(out)
        print("Validated the immutable scheduler, simulator, remote installation and cross-host parity")
        return
    bind_pool(frozen,args.local_workers,{"host":args.host,"worker":worker,
              "remote_workers":args.remote_workers,"retry_seconds":120})
    # Preserve the original lock, schema, deterministic jobs, duplicate protection and scientific tests.
    sys.argv = [str(out/"market_bids.py"),"run","--output",str(out),"--workers",
                str(args.local_workers+args.remote_workers)]
    frozen.main()


if __name__ == "__main__":
    main()
