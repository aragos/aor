"""Stage compiled challengers over the registered Callisto release. Verify one complete pair."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

from campaign import HERE, dump, read, request, run_game, verify

INSTALL = """
import base64, hashlib, json, os, pathlib, re, shlex, sys, tempfile
os.umask(0o077)
p = json.load(sys.stdin)
base = pathlib.Path(p["worker"]).parent
manifest = (base / "manifest.json").read_bytes()
digest = lambda data: hashlib.sha256(data).hexdigest()
if digest(manifest) != p["manifest"] or digest((base / "slot-java").read_bytes()) != p["lease"]:
    raise ValueError("The installed base runtime or lease launcher differs")
for name, expected in json.loads(manifest)["hashes"].items():
    if digest((base / name).read_bytes()) != expected:
        raise ValueError("Base runtime mismatch: " + name)
root = pathlib.Path.home() / "aor-worker" / "human-four"
root.mkdir(parents=True, exist_ok=True)
identity = digest(json.dumps(p, sort_keys=True).encode())
target = root / identity
with tempfile.TemporaryDirectory(dir=root) as tmp:
    stage = pathlib.Path(tmp) / "bundle"
    stage.mkdir()
    for name, encoded in p["classes"].items():
        if not re.fullmatch(r"[A-Za-z0-9_$]+[.]class", name):
            raise ValueError("Invalid class name")
        (stage / name).write_bytes(base64.b64decode(encoded, validate=True))
    cp = str(target) + ":" + str(base / "runtime/classes") + ":" + str(base / "runtime/lib/*")
    launch = "#!/bin/sh\\nexec " + " ".join(shlex.quote(x) for x in
        [str(base / "slot-java"), cp, "HumanArena", str(base / "runtime/assets")]) + "\\n"
    (stage / "run").write_text(launch)
    (stage / "run").chmod(0o500)
    if not target.exists():
        stage.rename(target)
    if set(x.name for x in target.iterdir()) != {"run", *p["classes"]} or (target / "run").read_text() != launch:
        raise ValueError("Unexpected staged overlay")
    if any((target / n).read_bytes() != base64.b64decode(v) for n,v in p["classes"].items()):
        raise ValueError("Overlay verification failed")
print(str(target / "run"))
"""


def stage(home, paired):
    cfg = read(home / "study.json")
    verify(home, cfg)
    frozen = paired / "remote-runtimes" / cfg["runtime"]
    registered = read(frozen / "parity.json")
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "--", registered["host"]]
    lease = HERE.parent / "callisto/slot-java"
    payload = dict(worker=registered["worker"],
                   manifest=hashlib.sha256((frozen / "staging/manifest.json").read_bytes()).hexdigest(),
                   lease=hashlib.sha256(lease.read_bytes()).hexdigest(),
                   classes={n:base64.b64encode((home/"classes"/n).read_bytes()).decode() for n in cfg["binary"]})
    worker = subprocess.check_output([*ssh, "python3 -c " + shlex.quote(INSTALL)],
                                     input=dump(payload), text=True, timeout=100).strip()
    probe = request(cfg, cfg["strategies"][0], 45983, 1, mode="pair", rival="HARD")
    expected = run_game(home, cfg, probe)
    actual = json.loads(subprocess.check_output([*ssh, shlex.quote(worker)], text=True,
                                                input=dump(probe)+"\n", timeout=150))
    if actual != expected:
        raise ValueError("The remote terminal pair differs from the local referee")
    data = dict(host=registered["host"], worker=worker, remote_workers=8, runtime=cfg["runtime"],
                digest=expected["candidate"]["commandDigest"])
    with tempfile.NamedTemporaryFile(dir=home, delete=False, mode="w") as f:
        json.dump(data, f)
    os.replace(f.name, home / "remote.json")
    return data


if __name__ == "__main__":
    import sys
    os.umask(0o077)
    print(json.dumps(stage(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())))
