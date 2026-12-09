"""Generate a per-user macOS LaunchAgent for the frozen campaign coordinator."""

import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

from readiness import package
from worker import atomic

LABEL = "dev.aragos.aor.hard-campaign"


def definition(root):
    package(root)
    java_home = subprocess.check_output(["/usr/libexec/java_home"], text=True).strip()
    node = shutil.which("node")
    if node is None:
        raise ValueError("The campaign LaunchAgent needs the production Node executable.")
    if not (root / "rehearsal-result.json").is_file():
        raise ValueError("The campaign LaunchAgent needs the successful frozen-bundle rehearsal.")
    path = os.pathsep.join(map(str, (Path(java_home) / "bin", Path(node).parent,
                                   "/usr/bin", "/bin", "/usr/sbin", "/sbin")))
    return {
        "Label": LABEL,
        "ProgramArguments": [
            "/usr/bin/caffeinate", "-i", sys.executable, "-B",
            str(root / "bundle/unattended.py"), "run", "--output", str(root),
        ],
        "WorkingDirectory": str(root),
        "EnvironmentVariables": {"PATH": path, "JAVA_HOME": java_home, "PYTHONUNBUFFERED": "1"},
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 60,
        "StandardOutPath": str(root / "campaign.log"),
        "StandardErrorPath": str(root / "campaign.error.log"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    path = root / (LABEL + ".plist")
    atomic(path, plistlib.dumps(definition(root)))
    print(path)


if __name__ == "__main__":
    main()
