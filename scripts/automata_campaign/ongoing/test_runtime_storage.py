"""Frozen input sharing preserves manifests, old registrations and independent builds."""

from pathlib import Path
import tempfile
import unittest

import runtime


class RuntimeStorageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.runtimes = self.home / "runtimes"

    def register(self, release, content):
        stage = self.home / "stage"
        library = stage / "lib" / "example.jar"
        library.parent.mkdir(parents=True)
        library.write_bytes(content)
        files = {"lib/example.jar": runtime.sha256(library)}
        manifest = stage / "manifest.json"
        manifest.write_text(runtime.setup_key(dict(release=release, files=files)))
        directory = self.runtimes / release / runtime.sha256(manifest)
        directory.parent.mkdir(parents=True)
        runtime.share_frozen_inputs(self.runtimes, stage, files)
        stage.rename(directory)
        return directory

    def test_identical_bytes_share_storage_and_pass_both_manifest_checks(self):
        original = self.register("first", b"frozen")
        second = self.register("second", b"frozen")
        self.assertTrue((original / "lib/example.jar").samefile(second / "lib/example.jar"))
        for pack in (original, second):
            self.assertEqual(runtime.manifest(self.home, pack.parent.name, pack.name)[0], pack)

    def test_same_name_and_size_with_changed_content_gets_private_storage(self):
        original = self.register("first", b"old")
        second = self.register("second", b"new")
        self.assertFalse((original / "lib/example.jar").samefile(second / "lib/example.jar"))
        self.assertEqual((second / "lib/example.jar").read_bytes(), b"new")

    def test_writable_legacy_file_cannot_modify_new_registration(self):
        original = self.register("legacy", b"original")
        old = original / "lib/example.jar"
        old.chmod(0o644)
        second = self.register("second", b"original")
        old.write_bytes(b"modified")
        self.assertEqual((second / "lib/example.jar").read_bytes(), b"original")
