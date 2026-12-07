"""Exercise the standalone preflight with fixed package and launcher fixtures."""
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
import omarchy_preflight as preflight


class OmarchyPreflightTests(unittest.TestCase):
    def setUp(self):
        for replacement in (
            patch.object(preflight.sys, "platform", "linux"),
            patch.object(preflight.platform, "machine", return_value="x86_64"),
            patch.object(preflight.os, "geteuid", return_value=1000, create=True),
        ):
            self.addCleanup(replacement.stop)
            replacement.start()
        package = patch.object(preflight.subprocess, "run", return_value=self.package("omarchy 4.6.0-1\n"))
        self.run_package = package.start()
        self.addCleanup(package.stop)
        lookup = patch.object(preflight.shutil, "which", side_effect=lambda cmd, **_: f"/usr/bin/{cmd}")
        self.lookup = lookup.start()
        self.addCleanup(lookup.stop)

    @staticmethod
    def package(output, status=0):
        return subprocess.CompletedProcess([], status, stdout=output)

    def test_supported_pin_uses_only_the_fixed_local_query_and_passive_lookup(self):
        report = preflight.inspect()
        self.assertEqual(report["state"], "base-matched")
        self.assertEqual(report["observed_version"], "4.6.0-1")
        self.assertEqual(report["launcher"], "webapp-and-browser")
        self.assertEqual(report["helpers"], {"omarchy": True, "browser": True, "webapp": True})
        self.run_package.assert_called_once_with(
            ["/usr/bin/pacman", "-Q", "omarchy"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=3, encoding="utf-8", errors="replace", check=False,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
        self.assertEqual({call.kwargs["path"] for call in self.lookup.call_args_list}, {"/usr/bin:/bin"})
        self.assertNotIn("/usr/bin", json.dumps(report))

    def test_missing_webapp_passes_with_browser_fallback(self):
        self.lookup.side_effect = lambda cmd, **_: None if cmd == "omarchy-launch-webapp" else cmd
        report = preflight.inspect()
        self.assertEqual((report["state"], report["launcher"]), ("base-matched", "browser-only"))

    def test_required_helpers_hold_without_running_any_launcher(self):
        for missing in ("omarchy", "xdg-open"):
            with self.subTest(missing=missing):
                self.lookup.side_effect = lambda cmd, **_: None if cmd == missing else cmd
                report = preflight.inspect()
                self.assertEqual((report["state"], report["reason"]), ("review", "launcher-unverified"))
                self.assertIsNone(report["launcher"])
        self.assertEqual(self.run_package.call_count, 2)

    def test_old_new_and_different_package_revisions_hold(self):
        for version in ("4.5.0-1", "4.7.0-1", "4.6.0-2"):
            with self.subTest(version=version):
                self.run_package.return_value = self.package(f"omarchy {version}\n")
                report = preflight.inspect()
                self.assertEqual((report["reason"], report["observed_version"]), ("version-mismatch", version))
                self.assertIsNone(report["helpers"])
        self.lookup.assert_not_called()

    def test_malformed_or_conflicting_record_has_no_echo(self):
        for record in ("", "other 4.6.0-1\n", "omarchy 4.6.0-1 extra\n", "omarchy 4.6.0-1\nomarchy 4.7.0-1",
                       "omarchy /private-account-marker\n", "omarchy\n4.6.0-1\n", "omarchy 4.6.0-1\n\n"):
            with self.subTest(record=record):
                self.run_package.return_value = self.package(record)
                report = preflight.inspect()
                self.assertEqual(report["reason"], "package-record-unverified")
                self.assertIsNone(report["observed_version"])
                self.assertNotIn("private-account-marker", json.dumps(report))
        self.lookup.assert_not_called()

    def test_unavailable_query_holds_without_missing_package_claim(self):
        self.run_package.return_value = self.package("omarchy 4.6.0-1\n", 1)
        self.assertEqual(preflight.inspect()["reason"], "package-query-unavailable")
        for error in (PermissionError(), FileNotFoundError(), subprocess.TimeoutExpired(["pacman"], 3)):
            with self.subTest(error=error):
                self.run_package.side_effect = error
                self.assertEqual(preflight.inspect()["reason"], "package-query-unavailable")
        self.lookup.assert_not_called()

    def test_other_platform_architecture_and_admin_skip_package_query(self):
        for target, override, reason in (
            ("platform", "win32", "unsupported-platform"),
            ("machine", "aarch64", "unsupported-architecture"),
            ("machine", "", "architecture-unverified"),
            ("geteuid", 0, "ordinary-user-required"),
        ):
            with self.subTest(target=target):
                if target == "platform":
                    replacement = patch.object(preflight.sys, target, override)
                else:
                    module = preflight.platform if target == "machine" else preflight.os
                    replacement = patch.object(module, target, return_value=override)
                with replacement:
                    self.assertEqual(preflight.inspect()["reason"], reason)
        self.run_package.assert_not_called()
        self.lookup.assert_not_called()


@unittest.skipUnless(sys.platform == "linux", "Linux entry point fixture")
class PreflightEntryPointTests(unittest.TestCase):
    def test_real_entry_point_ignores_path_and_writes_no_account_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trap = root / "pacman"
            trap.write_text('#!/bin/sh\n: > "$HOME/called"\nprintf "omarchy 4.6.0-1\\n"\n')
            trap.chmod(0o700)
            env = {"HOME": directory, "PATH": directory, "LC_ALL": "C"}
            args = [sys.executable, "-I", "-B", str(ROOT / "scripts/omarchy_preflight.py")]
            completed = subprocess.run([*args, "--json"], env=env, text=True, capture_output=True, timeout=8)
            report = json.loads(completed.stdout)
            self.assertEqual(completed.returncode, int(report["state"] == "review"))
            self.assertEqual((report["schema"], report["mode"]), (1, "read-only"))
            self.assertFalse(completed.stderr)
            self.assertNotIn(directory, completed.stdout)
            text = subprocess.run(args, env=env, text=True, capture_output=True, timeout=8)
            self.assertEqual(text.returncode, completed.returncode)
            self.assertIn(report["state"], text.stdout)
            self.assertEqual(list(root.iterdir()), [trap])


if __name__ == "__main__":
    unittest.main()
