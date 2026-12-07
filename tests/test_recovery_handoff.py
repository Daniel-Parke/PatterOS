"""The recovery planner accepts bounded evidence and never contacts a service manager."""
from contextlib import redirect_stdout
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import recovery_handoff as recovery

NOW = 2000000000
BOOT = "1" * 32
REQUEST = "2" * 32
REVISION = "3" * 64


def packet(scope="system", now=NOW):
    target = "coordinator" if scope == "system" else "user-coordinator"
    return {
        "schema": 1, "observed_at": now - 3, "host": "fixture-one",
        "boot": {"stage": "userspace", "generation": BOOT, "mounts": "verified"},
        "service": {"target": target, "scope": scope, "definition": "verified", "revision": REVISION,
                    "desired": "running", "state": "failed", "health": "failed", "return": "unknown",
                    "work": "drained", "manager": "admin-ready" if scope == "system" else "owner-ready"},
        "attempt": {"request_id": REQUEST, "lookup": "new", "outstanding": "none"},
        "approval": {"action": "restart_service", "request_id": REQUEST, "host": "fixture-one",
                     "boot_generation": BOOT, "target": target, "revision": REVISION, "grant": "active",
                     "issued_at": now - 5, "expires_at": now + 120},
    }


class GraphicalSessionTests(unittest.TestCase):
    def evidence(self, state="locked"):
        data = packet()
        data["schema"] = 2
        data["graphical_session"] = {
            "source": "session-manager" if state == "absent" else "secure-compositor",
            "state": state, "boot_generation": BOOT, "observed_at": NOW - 5,
        }
        data["approval"] = None
        data["service"].update(state="active", health="ready", **{"return": "verified"})
        return data

    def inspect(self, evidence, exit_code):
        output = io.StringIO()
        with patch.object(recovery, "read_packet", return_value=evidence), patch.object(
            recovery.time, "time", return_value=NOW
        ), redirect_stdout(output):
            self.assertEqual(recovery.main(["plan", "--evidence", "fixture.json"]), exit_code)
        return json.loads(output.getvalue())

    def test_post_unlock_reports_locked_unlocked_and_absent_without_changing_service(self):
        for state in ("locked", "unlocked", "absent"):
            with self.subTest(state=state):
                plan = self.inspect(self.evidence(state), 0)
                self.assertEqual((plan["schema"], plan["graphical_session"], plan["decision"]), (2, state, "available"))
                self.assertNotIn(BOOT, json.dumps(plan))
                self.assertNotIn("fixture-one", json.dumps(plan))
        data = self.evidence()
        data["schema"] = 1
        self.assertEqual(self.inspect(data, 2)["decision"], "invalid")
        del data["graphical_session"]
        self.assertNotIn("graphical_session", self.inspect(data, 0))

    def test_encrypted_boot_suppresses_session_and_needs_attended_console(self):
        evidence = self.evidence("absent")
        evidence["boot"] = {"stage": "locked", "generation": None, "mounts": "unknown"}
        plan = self.inspect(evidence, 1)
        self.assertEqual((plan["decision"], plan["graphical_session"]), ("attended-required", "unknown"))
        self.assertNotIn("handoff", plan)

    def test_session_without_current_matching_evidence_stays_unknown(self):
        for override in (None, {"observed_at": NOW - 35}, {"observed_at": NOW - 1},
                         {"boot_generation": "e" * 32}):
            with self.subTest(override=override):
                evidence = self.evidence()
                if override is None:
                    evidence["graphical_session"] = None
                else:
                    evidence["graphical_session"].update(override)
                self.assertEqual(self.inspect(evidence, 0)["graphical_session"], "unknown")
        stale = self.evidence()
        stale["observed_at"] = NOW - recovery.MAX_EVIDENCE_AGE - 1
        plan = self.inspect(stale, 1)
        self.assertEqual((plan["decision"], plan["graphical_session"]), ("blocked", "unknown"))

    def test_lock_hint_and_wrong_observer_do_not_certify_session(self):
        for override in ({"source": "logind-hint"}, {"source": "session-manager"}, {"state": "absent"}):
            with self.subTest(override=override):
                evidence = self.evidence()
                evidence["graphical_session"].update(override)
                self.assertEqual(self.inspect(evidence, 2)["decision"], "invalid")


class RecoveryHandoffTests(unittest.TestCase):
    def decision(self, evidence, expected):
        result = recovery.evaluate(evidence, NOW)
        self.assertEqual(result["decision"], expected, result)
        self.assertEqual(result["mode"], "plan-only")
        self.assertEqual("handoff" in result, expected == "handoff-ready")
        return result

    def test_exact_owner_and_administrator_handoffs(self):
        cases = (
            ("system", "patterstage.service"),
            ("user", "patterstage-coordinator.service"),
        )
        for scope, unit in cases:
            with self.subTest(scope=scope):
                result = self.decision(packet(scope), "handoff-ready")
                self.assertEqual(result["handoff"], {
                    "action": "restart_service", "scope": scope, "unit": unit, "host": "fixture-one",
                    "boot_generation": BOOT, "revision": REVISION, "request_id": REQUEST,
                    "expires_at": NOW + 120,
                })

    def test_firmware_unlock_and_unknown_boot_do_not_offer_restart(self):
        for stage, expected in (("firmware", "attended-required"), ("locked", "attended-required"),
                                ("unknown", "blocked")):
            evidence = packet()
            evidence["boot"] = {"stage": stage, "generation": None, "mounts": "unknown"}
            self.decision(evidence, expected)
        for overrides in ({"mounts": "wrong"}, {"mounts": "unknown"}, {"generation": None}):
            evidence = packet()
            evidence["boot"].update(overrides)
            self.decision(evidence, "blocked")

    def test_health_and_transport_are_independent(self):
        evidence = packet()
        evidence["approval"] = None
        evidence["service"].update(state="active", health="ready", work="running", **{"return": "unavailable"})
        self.decision(evidence, "check-connectivity")
        evidence["service"]["return"] = "verified"
        self.decision(evidence, "available")

    def test_authenticated_return_preserves_unresolved_request_hold(self):
        evidence = packet()
        evidence["approval"] = None
        evidence["service"].update(state="active", health="ready", **{"return": "verified"})
        for lookup in ("unknown", "reserved"):
            with self.subTest(lookup=lookup):
                evidence["attempt"]["lookup"] = lookup
                self.decision(evidence, "reconcile")
        evidence["attempt"]["lookup"] = "finished"
        self.decision(evidence, "available")
        evidence["attempt"]["request_id"] = None
        self.decision(evidence, "reconcile")
        evidence["attempt"]["lookup"] = "unknown"
        self.decision(evidence, "available")

    def test_boot_comparison_requires_a_fresh_current_and_earlier_matched_baseline(self):
        current = packet()
        previous = packet(now=NOW - recovery.MAX_EVIDENCE_AGE - 1)
        self.assertEqual(recovery.compare_boot(previous, current, NOW)["state"], "same-generation")
        cases = (
            ("different host", {"host": "other"}, {}),
            ("equal time", {"observed_at": current["observed_at"]}, {}),
            ("reversed time", {"observed_at": NOW}, {}),
            ("stale current", {}, {"observed_at": NOW - recovery.MAX_EVIDENCE_AGE - 1}),
            ("future current", {}, {"observed_at": NOW + 1}),
            ("absent earlier generation", {"boot": {**previous["boot"], "generation": None}}, {}),
            ("disk still locked", {}, {"boot": {"stage": "locked", "generation": None, "mounts": "unknown"}}),
            ("current mount unknown", {}, {"boot": {**current["boot"], "mounts": "unknown"}}),
        )
        for label, prior_changes, current_changes in cases:
            with self.subTest(label=label):
                comparison = recovery.compare_boot(previous | prior_changes, current | current_changes, NOW)
                self.assertEqual(comparison["state"], "unverified")

    def test_real_cli_compares_boot_without_upgrading_terminal_disposition_or_approval(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            earlier = root / "earlier.json"
            current = root / "current.json"
            now = int(time.time())
            earlier.write_text(json.dumps(packet(now=now - 60)))
            evidence = packet(now=now)
            evidence["approval"] = None
            evidence["attempt"]["lookup"] = "finished"
            evidence["service"].update(state="active", health="ready", **{"return": "verified"})
            cmd = [sys.executable, "-I", "-B", ROOT / "scripts/recovery_handoff.py", "plan", "--evidence", current]

            def run(args, expected_code):
                current.write_text(json.dumps(evidence))
                completed = subprocess.run(cmd + args, text=True, capture_output=True, timeout=8)
                self.assertEqual(completed.returncode, expected_code, completed.stderr)
                return json.loads(completed.stdout)

            baseline = run([], 0)
            self.assertEqual(baseline["decision"], "available")
            self.assertNotIn("boot_comparison", baseline)
            option = ["--previous-evidence", earlier]
            same = run(option, 0)
            self.assertEqual(same.pop("boot_comparison")["state"], "same-generation")
            self.assertEqual(same, baseline)

            new_boot = "9" * 32
            evidence["boot"]["generation"] = new_boot
            evidence["attempt"].update(lookup="reserved", outstanding="pending")
            plan = run(option, 1)
            self.assertEqual((plan["decision"], plan["boot_comparison"]["state"]),
                             ("reconcile", "changed-generation"))
            evidence["attempt"].update(lookup="new", outstanding="none")
            evidence["service"].update(state="failed", health="failed", **{"return": "unknown"})
            plan = run(option, 1)
            self.assertEqual((plan["decision"], plan["boot_comparison"]["state"]),
                             ("blocked", "changed-generation"))
            for value in (BOOT, new_boot, REQUEST, "fixture-one", name, "handoff"):
                self.assertNotIn(value, json.dumps(plan))

            earlier.write_text('{"secret":"marker-never-echo"}')
            invalid = run(option, 2)
            self.assertEqual(invalid["decision"], "invalid")
            self.assertNotIn("marker-never-echo", json.dumps(invalid))

    def test_unsafe_or_unknown_unit_state_and_work_block(self):
        for changes in ({"definition": "changed"}, {"scope": "user"}, {"revision": None},
                        {"state": "inactive"}, {"state": "starting"}, {"desired": "stopped"},
                        {"desired": "unknown"}, {"health": "unknown"}, {"work": "running"},
                        {"work": "unknown"}, {"manager": "unconfigured"}, {"manager": "owner-ready"}):
            with self.subTest(changes=changes):
                evidence = packet()
                evidence["service"].update(changes)
                self.decision(evidence, "blocked")

    def test_expiry_revocation_and_identity_require_fresh_matching_evidence(self):
        for changed in ({"grant": "revoked"}, {"grant": "unknown"}, {"expires_at": NOW},
                        {"expires_at": NOW + 500}, {"issued_at": NOW + 1}, {"host": "other"},
                        {"boot_generation": "4" * 32}, {"target": "user-coordinator"}, {"revision": "4" * 64}):
            with self.subTest(changed=changed):
                evidence = packet()
                evidence["approval"].update(changed)
                self.decision(evidence, "blocked")
        for observed in (NOW + 1, NOW - recovery.MAX_EVIDENCE_AGE - 1):
            evidence = packet()
            evidence["observed_at"] = observed
            self.decision(evidence, "blocked")

    def test_pending_lost_or_duplicate_requests_pause_for_reconciliation(self):
        for changes in ({"outstanding": "pending"}, {"outstanding": "unknown"},
                        {"lookup": "reserved"}, {"lookup": "finished"}, {"lookup": "unknown"},
                        {"request_id": None}, {"request_id": "7" * 32}):
            with self.subTest(changes=changes):
                evidence = packet()
                evidence["attempt"].update(changes)
                self.decision(evidence, "reconcile")

    def test_invalid_actions_unknown_fields_and_credentials_are_rejected(self):
        for changed in ({"action": "reboot"}, {"action": "package_maintenance"},
                        {"target": "unrelated.service"}, {"expires_at": True},
                        {"password": "do-not-echo"}):
            with self.subTest(changed=changed):
                evidence = packet()
                evidence["approval"].update(changed)
                with self.assertRaises(ValueError) as error:
                    recovery.evaluate(evidence, NOW)
                self.assertNotIn("do-not-echo", str(error.exception))

    def test_bounded_unique_json_and_no_symlink(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            document = root / "evidence.json"
            document.write_text('{"schema":1,"schema":1}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                recovery.read_packet(document)
            document.write_bytes(b"x" * (recovery.MAX_PACKET_BYTES + 1))
            with self.assertRaisesRegex(ValueError, "byte limit"):
                recovery.read_packet(document)
            alias = root / "alias"
            alias.symlink_to(document)
            with self.assertRaises(OSError):
                recovery.read_packet(alias)
            fifo = root / "fifo"
            os.mkfifo(fifo)
            with self.assertRaisesRegex(ValueError, "regular file"):
                recovery.read_packet(fifo)

    def test_real_cli_uses_no_service_or_privilege_commands(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            binaries = root / "bin"
            binaries.mkdir()
            for program in ("systemctl", "loginctl", "sudo", "pkexec", "curl"):
                trap = binaries / program
                trap.write_text("#!/bin/sh\n: > \"$HOME/called\"\nexit 99\n")
                trap.chmod(0o700)
            evidence = packet(now=int(time.time()))
            snapshot = root / "evidence.json"
            snapshot.write_text(json.dumps(evidence))
            env = {"HOME": name, "PATH": f"{binaries}:/usr/bin:/bin", "LC_ALL": "C"}
            cmd = [sys.executable, "-I", "-B", ROOT / "scripts/recovery_handoff.py", "plan", "--evidence", snapshot]
            ready = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=8)
            self.assertEqual(ready.returncode, 0, ready.stderr)
            self.assertEqual(json.loads(ready.stdout)["decision"], "handoff-ready")
            denied = copy.deepcopy(evidence)
            denied["approval"]["grant"] = "revoked"
            snapshot.write_text(json.dumps(denied))
            rejected = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=8)
            self.assertEqual(rejected.returncode, 1)
            self.assertEqual(json.loads(rejected.stdout)["decision"], "blocked")
            snapshot.write_text('{"secret":"marker-never-echo"}')
            invalid = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=8)
            self.assertEqual(invalid.returncode, 2)
            self.assertNotIn("marker-never-echo", invalid.stdout + invalid.stderr)
            self.assertFalse((root / "called").exists())
            self.assertFalse((root / ".local").exists())


if __name__ == "__main__":
    unittest.main()
