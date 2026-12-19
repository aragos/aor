"""Prepare a self-contained, per-run login monitor without editing the frozen experiment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import tempfile
import time


def prepare(root, recipient):
    manifest = (root / "manifest.json").read_bytes()
    fingerprint = hashlib.sha256(manifest).hexdigest()
    if (json.loads(manifest)["smoke"] or
            json.loads((root / "verified.json").read_bytes())["manifest"] != fingerprint):
        raise ValueError("A verified full campaign is required")
    if not re.fullmatch(r"[\w.+-]+@[\w.-]+", recipient):
        raise ValueError("Expected one verified Gmail account")
    folder = root / "notifications"
    if folder.exists():
        raise FileExistsError("The existing notification state must be preserved")
    label = "dev.aragos.aor.strategy-" + fingerprint[:16]
    agent = dict(Label=label + "-mail", RunAtLoad=True, StartInterval=60,
                 StartCalendarInterval=dict(Hour=9, Minute=0), ThrottleInterval=10,
                 WatchPaths=[str(root / item) for item in
                             ("status.json", "stopped", "pause", "finished", "review.json")],
                 ProgramArguments=["/usr/bin/python3", "-B", str(folder / "monitor.py")],
                 WorkingDirectory=str(folder), Umask=0o077,
                 EnvironmentVariables={"PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
                 StandardErrorPath=str(folder / "monitor.err.log"),
                 StandardOutPath=str(folder / "monitor.log"))
    config = dict(manifest=fingerprint, recipient=recipient, coordinator=label, enrolled=time.time())
    plist = agent["Label"] + ".plist"
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "notifications"
        stage.mkdir(mode=0o700)
        for name in ("monitor.py", "gmail.py", "health.py", "briefing.py"):
            shutil.copyfile(Path(__file__).with_name(name), stage / name)
        (stage / "config.json").write_text(json.dumps(config, indent=2) + "\n")
        (stage / plist).write_bytes(plistlib.dumps(agent))
        stage.rename(folder)
    return folder / plist


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("recipient")
    args = parser.parse_args()
    os.umask(0o077)
    print(prepare(args.root.resolve(), args.recipient))
