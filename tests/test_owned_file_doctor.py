"""Check one intentionally bounded overlay root through the real doctor CLI."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import owned_file_doctor as doctor


def record(body):
    return {"bytes": len(body), "sha256": sha256(body).hexdigest()}


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "O_PATH"), "requires Linux descriptor checks")
class DoctorTests(unittest.TestCase):
    def setUp(self):
        clean = tempfile.TemporaryDirectory()
        self.addCleanup(clean.cleanup)
        self.scratch = Path(clean.name)
        self.root = self.scratch / "overlay"
        self.root.mkdir()
        self.manifest = self.scratch / "manifest.json"

    def write_manifest(self, entries):
        body = json.dumps({"schema": 1, "files": entries}, sort_keys=True).encode()
        self.manifest.write_bytes(body)
        return sha256(body).hexdigest()

    def cli(self, pin, *args, root=None, manifest=None):
        completed = subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "scripts/owned_file_doctor.py"),
             "--root", str(self.root if root is None else root), "--manifest",
             str(self.manifest if manifest is None else manifest), "--manifest-sha256", pin, *args],
            capture_output=True, text=True, timeout=5,
        )
        self.assertFalse(completed.stderr)
        self.assertNotIn(str(self.scratch), completed.stdout)
        return completed.returncode, json.loads(completed.stdout)

    def test_normal_cli_reports_match_missing_same_size_and_size_changes(self):
        entries = {"a": b"old", "b": b"none", "sub/c": b"same", "d": b"x"}
        pin = self.write_manifest({name: record(body) for name, body in entries.items()})
        (self.root / "a").write_bytes(b"new")
        (self.root / "d").write_bytes(b"larger")
        (self.root / "sub").mkdir()
        (self.root / "sub/c").write_bytes(b"same")
        (self.root / "unlisted").write_bytes(b"owner")
        before = sorted(self.root.rglob("*"))
        code, result = self.cli(pin)
        self.assertEqual((code, result["mode"], result["authority"]), (1, "read-only", "none"))
        self.assertEqual(result["files"], [
            {"path": "a", "state": "changed"}, {"path": "b", "state": "missing"},
            {"path": "d", "state": "changed"}, {"path": "sub/c", "state": "match"},
        ])
        self.assertEqual(self.cli(pin, "--path", "sub/c")[0], 0)
        self.assertEqual(sorted(self.root.rglob("*")), before)
        self.assertEqual((self.root / "a").read_bytes(), b"new")
        self.assertEqual((self.root / "unlisted").read_bytes(), b"owner")

    def test_unlisted_paths_require_no_access_to_overlay_root(self):
        pin = self.write_manifest({"owned": record(b"x")})
        absent_root = self.scratch / "absent"
        code, result = self.cli(pin, "--path", "owner.txt", root=absent_root)
        self.assertEqual((code, result["reason"]), (1, None))
        self.assertEqual(result["files"], [{"path": "owner.txt", "state": "unowned"}])
        code, result = self.cli(pin, root=absent_root)
        self.assertEqual((code, result["reason"]), (1, "root-unverified"))
        self.assertEqual(result["files"], [{"path": "owned", "state": "unverified"}])

    def test_external_or_noncanonical_requests_stop_before_manifest_access(self):
        nonexistent = self.scratch / "missing-manifest"
        for path in (str(self.scratch / "outside"), "../outside", "a/../../outside", "a//b", "./a", r"a\b"):
            with self.subTest(path=path):
                code, result = self.cli("0" * 64, "--path", path, manifest=nonexistent)
                self.assertEqual((code, result["reason"], result["files"]), (2, "invalid-path", []))

    def test_traversing_manifest_entries_and_conflicting_shapes_fail_closed(self):
        for path in ("/outside", "../outside", "a//b", "a/./b"):
            with self.subTest(path=path):
                pin = self.write_manifest({path: record(b"x")})
                code, result = self.cli(pin)
                self.assertEqual((code, result["reason"], result["files"]), (2, "invalid-path", []))
        pin = self.write_manifest({"a": record(b"x"), "a/b": record(b"y")})
        self.assertEqual(self.cli(pin)[1]["reason"], "conflicting-manifest-paths")

    def test_external_links_non_regular_and_symlinked_parent_are_unsafe(self):
        outside = self.scratch / "outside"
        outside.mkdir()
        exterior = outside / "marker"
        exterior.write_bytes(b"external")
        (self.root / "leaf").symlink_to(exterior)
        (self.root / "parent").symlink_to(outside, target_is_directory=True)
        os.link(exterior, self.root / "hard")
        os.mkfifo(self.root / "fifo")
        (self.root / "directory").mkdir()
        names = ("leaf", "parent/marker", "hard", "fifo", "directory")
        pin = self.write_manifest({name: record(b"external") for name in names})
        code, result = self.cli(pin)
        self.assertEqual(code, 1)
        self.assertEqual({row["state"] for row in result["files"]}, {"unsafe"})
        self.assertEqual(len(result["files"]), len(names))
        self.assertEqual(exterior.read_bytes(), b"external")

    def test_root_and_manifest_symlinks_hold(self):
        (self.root / "owned").write_bytes(b"x")
        pin = self.write_manifest({"owned": record(b"x")})
        alias = self.scratch / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(self.cli(pin, root=alias)[1]["reason"], "root-unverified")
        view = self.scratch / "view.json"
        view.symlink_to(self.manifest)
        self.assertEqual(self.cli(pin, manifest=view)[1]["reason"], "unsafe")
        manifest_alias = self.scratch / "manifest-dir"
        manifest_alias.symlink_to(self.scratch, target_is_directory=True)
        self.assertEqual(self.cli(pin, manifest=manifest_alias / self.manifest.name)[1]["state"], "invalid")

    def test_manifest_requires_independent_hash_rejects_duplicates_and_limits(self):
        pin = self.write_manifest({"owned": record(b"x")})
        self.assertEqual(self.cli("Z" * 64)[1]["reason"], "invalid-manifest-pin")
        self.manifest.write_bytes(self.manifest.read_bytes() + b"\n")
        self.assertEqual(self.cli(pin)[1]["reason"], "manifest-pin-mismatch")
        duplicate = b'{"schema":1,"schema":1,"files":{}}'
        self.manifest.write_bytes(duplicate)
        self.assertEqual(self.cli(sha256(duplicate).hexdigest())[1]["reason"], "duplicate-field")
        oversized = b"x" * (doctor.MAX_MANIFEST_BYTES + 1)
        self.manifest.write_bytes(oversized)
        self.assertEqual(self.cli(sha256(oversized).hexdigest())[1]["reason"], "limit-exceeded")
        pin = self.write_manifest({"a": dict(record(b"x"), bytes=doctor.MAX_BYTES),
                                   "b": record(b"x")})
        self.assertEqual(self.cli(pin)[1]["reason"], "limit-exceeded")

    def test_oversized_integer_with_matching_pin_returns_redacted_invalid(self):
        marker = b"9182736450" * 650
        body = (b'{"schema":1,"files":{"owned":{"bytes":' + marker
                + b',"sha256":"' + b"0" * 64 + b'"}}}')
        self.assertLess(len(body), doctor.MAX_MANIFEST_BYTES)
        self.manifest.write_bytes(body)
        code, result = self.cli(sha256(body).hexdigest())
        self.assertEqual(code, 2)
        self.assertEqual(result, {"schema": 1, "mode": "read-only", "authority": "none",
                                  "state": "invalid", "reason": "invalid-manifest", "files": []})
        self.assertNotIn(marker[:10].decode(), json.dumps(result))

    def test_nested_mount_is_held_before_opening_file_content(self):
        (self.root / "nested").mkdir()
        (self.root / "nested/file").write_bytes(b"x")
        pin = self.write_manifest({"nested/file": record(b"x")})
        root_inode = self.root.stat().st_ino
        with patch.object(doctor, "mount_id", side_effect=lambda fd: 1 if os.fstat(fd).st_ino == root_inode else 2):
            result = doctor.inspect(str(self.root), str(self.manifest), pin, [])
        self.assertEqual(result["files"], [{"path": "nested/file", "state": "unsafe"}])

    def test_mount_visibility_failure_does_not_claim_missing(self):
        (self.root / "owned").write_bytes(b"x")
        pin = self.write_manifest({"owned": record(b"x")})
        with patch.object(doctor, "mount_id", side_effect=PermissionError):
            result = doctor.inspect(str(self.root), str(self.manifest), pin, [])
        self.assertEqual(result["reason"], "root-unverified")
        self.assertEqual(result["files"], [{"path": "owned", "state": "unverified"}])


    def test_missing_proc_evidence_is_unverified_for_an_existing_file(self):
        target = self.root / "owned"
        target.write_bytes(b"x")
        pin = self.write_manifest({"owned": record(b"x")})
        target_inode = target.stat().st_ino

        def open_without_leaf_proc(path, *args, **kwargs):
            if (path.startswith(("/proc/self/fdinfo/", "/proc/self/fd/"))
                    and os.fstat(int(path.rsplit("/", 1)[1])).st_ino == target_inode
                    and path.startswith(blocked)):
                raise FileNotFoundError
            return open(path, *args, **kwargs)

        for blocked in ("/proc/self/fdinfo/", "/proc/self/fd/"):
            with self.subTest(blocked=blocked), patch.object(doctor, "open", create=True,
                                                           side_effect=open_without_leaf_proc):
                result = doctor.inspect(str(self.root), str(self.manifest), pin, [])
            self.assertEqual(result["files"], [{"path": "owned", "state": "unverified"}])

    def test_entry_replaced_during_check_is_unstable(self):
        target = self.root / "owned"
        target.write_bytes(b"x")
        replacement = self.scratch / "replacement"
        replacement.write_bytes(b"x")
        pin = self.write_manifest({"owned": record(b"x")})
        real_stat = os.stat

        def stat_after_replace(path, **kwargs):
            if path == "owned":
                replacement.replace(target)
            return real_stat(path, **kwargs)

        with patch.object(doctor.os, "stat", side_effect=stat_after_replace):
            result = doctor.inspect(str(self.root), str(self.manifest), pin, [])
        self.assertEqual(result["files"], [{"path": "owned", "state": "unstable"}])


if __name__ == "__main__":
    unittest.main()
