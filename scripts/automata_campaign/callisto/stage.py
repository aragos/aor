#!/usr/bin/env python3
"""Verify, package and stage the qualification runtime on a configured SSH worker."""
import argparse
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ARCHIVE_NAME = "qualification-runtime.tar.gz"


def ssh_host(value):
    if not value or value.startswith("-") or any(char.isspace() for char in value):
        raise argparse.ArgumentTypeError("Provide an SSH host alias or user@host.")
    return value


def stream_digest(stream):
    result = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1048576), b""):
        result.update(chunk)
    return result.hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return stream_digest(stream)


def write_archive(data, files):
    # Keep the historical gzip filename so the same frozen files reproduce the same remote ID.
    with gzip.GzipFile(filename=ARCHIVE_NAME, fileobj=data, mode="wb", compresslevel=1, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as tar:
            for source, name in files:
                info = tarfile.TarInfo(name)
                info.mode = 0o500 if name in {"run", "slot-java"} else 0o400
                info.size = source.stat().st_size
                with source.open("rb") as stream:
                    tar.addfile(info,stream)


def publish_json(temp, out, name, value):
    path = temp / name
    path.write_text(json.dumps(value, indent=2) + "\n")
    path.replace(out / name)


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
    with tempfile.TemporaryDirectory(dir=out) as directory:
        temp = Path(directory)
        export = temp / ARCHIVE_NAME
        # An interrupted SSH transfer releases the spool even if the process is killed.
        with (tempfile.TemporaryFile(dir=out) if options.stage else export.open("w+b")) as archive:
            write_archive(archive, files)
            size = archive.tell()
            archive.seek(0)
            checks = [digest(manifest), stream_digest(archive), digest(HERE / "run"), digest(HERE / "slot-java")]
            transport = {
                "manifestSha256": checks[0], "archiveSha256": checks[1], "wrapperSha256": checks[2],
                "slotLauncherSha256": checks[3], "bytes": size, "frozenFileCount": len(frozen),
                "reservedDiskGiB": 20, "maxWorkers": 10, "heapMiBPerWorker": 600, "jdkPath": "/usr/bin/java",
            }
            if options.stage:
                archive.seek(0)
                command = shlex.join(["python3", "-c", (HERE / "install.py").read_text(), *checks])
                result = subprocess.check_output(
                    ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", options.host, command],
                    stdin=archive,
                )
                receipt = json.loads(result)
                if (receipt["manifestSha256"] != checks[0] or receipt["archiveSha256"] != checks[1]
                        or receipt["verifiedFiles"] != len(frozen)):
                    raise ValueError("Remote verifier receipt differs from expected frozen manifest")

        with (out / "publication.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if options.stage:
                publish_json(temp, out, "installed.json", receipt)
            else:
                export.replace(out / ARCHIVE_NAME)
            publish_json(temp, out, "transport.json", transport)
        print(receipt["worker"] if options.stage else json.dumps(transport))


if __name__ == "__main__":
    main()
