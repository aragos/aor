"""Install or verify an immutable qualification runtime. Archive bytes arrive on standard input."""
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile

manifest_digest, package_digest, run_hash, slot_hash = sys.argv[1:]
if any(not re.fullmatch(r"[0-9a-f]{64}", value) for value in (manifest_digest, package_digest, run_hash, slot_hash)):
    raise ValueError("Every expected digest must be a full SHA-256 value")
os.umask(0o077)
root = Path.home() / "aor-worker" / "qualifications"
root.mkdir(mode=0o700, parents=True, exist_ok=True)
target = root / package_digest


def digest(path):
    with path.open("rb") as stream:
        result = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1048576), b""):
            result.update(chunk)
        return result.hexdigest()


def verify(bundle):
    if digest(bundle / "manifest.json") != manifest_digest:
        raise ValueError("Frozen manifest digest mismatch")
    expected = json.loads((bundle / "manifest.json").read_text())["hashes"]
    checks = dict(expected, **{"run": run_hash, "slot-java": slot_hash})
    if any(digest(bundle / name) != value for name, value in checks.items()):
        raise ValueError("A staged runtime file or launcher differs from the freeze")
    if set(checks) | {"manifest.json"} != {str(p.relative_to(bundle)) for p in bundle.rglob("*") if p.is_file()}:
        raise ValueError("An unexpected file is present in the staged runtime")
    return len(expected)


with tempfile.TemporaryDirectory(dir=root, prefix=".incoming-") as staging:
    incoming = Path(staging)
    archive = incoming / "runtime.tgz"
    if shutil.disk_usage(root).free < 20*1024**3 + 300*1024**2:
        raise RuntimeError("Space for staging while preserving the worker's 20 GiB reserve is unavailable")
    with archive.open("wb") as stream:
        shutil.copyfileobj(sys.stdin.buffer, stream)
    if digest(archive) != package_digest:
        raise ValueError("Transferred archive digest mismatch")
    if not target.exists():
        extracted = incoming / "verified"
        extracted.mkdir()
        with tarfile.open(archive) as tar:
            for member in tar:
                rel = Path(member.name)
                if not member.isfile() or rel.is_absolute() or ".." in rel.parts:
                    raise ValueError("Only ordinary files under the new runtime directory are supported")
                file = extracted / rel
                file.parent.mkdir(parents=True, exist_ok=True)
                with file.open("xb") as stream:
                    shutil.copyfileobj(tar.extractfile(member), stream)
                file.chmod(0o500 if member.name in {"run", "slot-java"} else 0o400)
        verify(extracted)
        try:
            extracted.rename(target)
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            # A concurrent installation can publish the identical archive first.

    count = verify(target)
print(json.dumps({"bundle": str(target), "manifestSha256": manifest_digest, "archiveSha256": package_digest,
                  "verifiedFiles": count, "slotLauncherSha256": slot_hash, "worker": str(target / "run")}))
