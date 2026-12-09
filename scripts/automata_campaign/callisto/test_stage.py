"""Exercise archive export, receipt verification and retry through the staging CLI."""

from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import stage


class StageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        asset = self.root / "runtime" / "model"
        asset.parent.mkdir()
        asset.write_text("model")
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({"hashes": {"runtime/model": stage.digest(asset)}}))
        self.out = self.root / "callisto"
        self.archive = self.out / "qualification-runtime.tar.gz"

    def invoke(self, *args):
        with patch.object(sys, "argv", ["stage", str(self.root), *args]), redirect_stdout(io.StringIO()):
            stage.main()

    def receipt(self, command, *, stdin):
        return json.dumps({
            "worker": "/frozen/run",
            "verifiedFiles": 1,
            "manifestSha256": stage.digest(self.manifest),
            "archiveSha256": hashlib.sha256(stdin.read()).hexdigest(),
        }).encode()

    def test_remote_stage_keeps_receipts_and_reproduces_exported_archive_identity(self):
        with patch.object(subprocess, "check_output", self.receipt):
            self.invoke("--stage", "--host", "test")
        self.assertFalse(any(self.out.rglob("*.tar.gz")))
        installed = json.loads((self.out / "installed.json").read_text())
        self.invoke()
        self.assertEqual(stage.digest(self.archive), installed["archiveSha256"])

    def test_failed_transfer_preserves_previous_export(self):
        self.invoke()
        original = self.archive.read_bytes()
        with patch.object(subprocess, "check_output", side_effect=subprocess.CalledProcessError(1, "ssh")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.invoke("--stage", "--host", "test")
        self.assertEqual(list(self.out.rglob("*.tar.gz")), [self.archive])
        self.assertEqual(self.archive.read_bytes(), original)
        self.assertFalse((self.out / "installed.json").exists())

    def test_wrong_archive_receipt_is_rejected(self):
        receipt = dict(manifestSha256=stage.digest(self.manifest), archiveSha256="wrong", verifiedFiles=1)
        with patch.object(subprocess, "check_output", return_value=json.dumps(receipt).encode()):
            with self.assertRaisesRegex(ValueError, "receipt"):
                self.invoke("--stage", "--host", "test")
        self.assertFalse((self.out / "installed.json").exists())
