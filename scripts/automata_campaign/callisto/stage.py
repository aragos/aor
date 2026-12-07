#!/usr/bin/env python3
"""Verify, package and stage the qualification runtime on a configured SSH worker."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent


def ssh_host(value):
    if not value or value.startswith("-") or any(char.isspace() for char in value):
        raise argparse.ArgumentTypeError("Provide an SSH host alias or user@host.")
    return value


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            result.update(chunk)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--stage", action="store_true", help="Transfer the verified archive and install atomically.")
    parser.add_argument("--host", type=ssh_host, help="SSH host alias or user@host for staging.")
    options = parser.parse_args()
    if options.stage and not options.host:
        parser.error("--stage requires --host")
    root = options.run_dir.resolve()
    out = root / "callisto"
    out.mkdir(exist_ok=True)
    manifest = root / "manifest.json"
    frozen = json.loads(manifest.read_text())["hashes"]
    for name, checksum in frozen.items():
        dest = Path(name)
        if dest.is_absolute() or ".." in dest.parts or not (name.startswith("runtime/") or name in {"PROTOCOL.md", "market_bids.py"}):
            raise ValueError(f"Unexpected qualification manifest entry {name}")
        if digest(root / dest) != checksum:
            raise ValueError(f"Frozen qualification input differs: {name}")
    files = [(manifest, "manifest.json"), *((root / f, f) for f in sorted(frozen)),
             (HERE / "run", "run"), (HERE / "slot-java", "slot-java")]
    archive = out / "qualification-runtime.tar.gz"
    with archive.open("wb") as data, gzip.GzipFile(fileobj=data, mode="wb", compresslevel=1, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as tar:
            for source, name in files:
                info = tarfile.TarInfo(name)
                info.mode = 0o500 if name in {"run", "slot-java"} else 0o400
                info.size = source.stat().st_size
                with source.open("rb") as stream:
                    tar.addfile(info,stream)
    checks = [digest(path) for path in (manifest,archive,HERE / "run",HERE / "slot-java")]
    transport = {"manifestSha256": checks[0], "archiveSha256": checks[1], "wrapperSha256": checks[2],
                 "slotLauncherSha256": checks[3], "bytes": archive.stat().st_size, "frozenFileCount": len(frozen),
                 "reservedDiskGiB": 20, "maxWorkers": 10, "heapMiBPerWorker": 600, "jdkPath": "/usr/bin/java"}
    (out / "transport.json").write_text(json.dumps(transport, indent=2)+"\n")
    if options.stage:
        command = shlex.join(["python3", "-c", (HERE / "install.py").read_text(), *checks])
        with archive.open("rb") as stream:
            result = subprocess.check_output(["ssh","-o","BatchMode=yes","-o","ConnectTimeout=8","--",options.host,command], stdin=stream)
        receipt = json.loads(result)
        if receipt["manifestSha256"] != checks[0] or receipt["verifiedFiles"] != len(frozen):
            raise ValueError("Remote verifier receipt differs from expected frozen manifest")
        (out / "installed.json").write_text(json.dumps(receipt, indent=2)+"\n")
        print(receipt["worker"])
    else:
        print(json.dumps(transport))


if __name__ == "__main__":
    main()
