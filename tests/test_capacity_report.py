"""Offline tests for the portable capacity contract."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from capacity_report import MAX_AGE_SECONDS, capacity_schema, check


NOW = 2_000_000_000


def measured(value, at=NOW):
    return {"state": "measured", "observed_at": at, "value": value}


def fixtures(platform="linux"):
    binding = {"runner_ref": "a" * 32, "generation": "b" * 32, "profile_sha256": "c" * 64, "scratch_ref": "d" * 32}
    metric = "psi-cpu-some" if platform == "linux" else "cpu-utilization"
    report = {
        "schema": 1, "kind": "capacity-report", "platform": platform, "scope": "runner", "binding": binding,
        "resources": {
            "cpu_millicores": measured(4000), "memory_mib": measured(4096), "scratch_bytes": measured(10_000),
            "gpu_free_mib": {"state": "unavailable", "observed_at": NOW, "reason": "visibility-denied"},
            "cpu_pressure": measured({"metric": metric, "basis_points": 0, "window_seconds": 10}),
        },
        "owner": {
            "state": "available", "observed_at": NOW - 1, "expires_at": NOW + 300,
            "reserve": {"cpu_millicores": 1000, "memory_mib": 1024, "scratch_bytes": 2000, "gpu_free_mib": None},
        },
        "gpu_qualification_sha256": None,
        "route": None,
    }
    context = {
        "as_of": NOW, "binding": deepcopy(binding),
        "required": {"cpu_millicores": 1000, "memory_mib": 1024, "scratch_bytes": 3000, "gpu_free_mib": None},
        "cpu_pressure": {"metric": metric, "max_basis_points": 500, "window_seconds": 10},
        "gpu_qualification_sha256": None,
        "required_route": None,
    }
    return report, context


class CapacityReport(unittest.TestCase):
    def assert_held(self, report, context, reason):
        self.assertEqual(check(report, context), {
            "schema": 1, "mode": "evidence-only", "result": "held", "reason": reason, "authority": "none",
        })

    def test_portable_cpu_capacity_is_independent_of_gpu(self):
        self.assertEqual(capacity_schema(), json.loads((REPO / "docs/readiness/capacity-v1.schema.json").read_bytes()))
        for platform in ("linux", "windows"):
            with self.subTest(platform=platform):
                report, context = fixtures(platform)
                self.assertEqual(check(report, context)["result"], "consistent")
                gpu_sample = report["resources"]["gpu_free_mib"]
                gpu_sample["observed_at"] = NOW - MAX_AGE_SECONDS - 1
                self.assertEqual(check(report, context)["result"], "consistent")
                context["required"]["gpu_free_mib"] = 1024
                self.assert_held(report, context, "gpu-stale")
                gpu_sample["observed_at"] = NOW
                self.assert_held(report, context, "gpu-unavailable")
                report["resources"]["gpu_free_mib"] = measured(0)
                self.assert_held(report, context, "gpu-qualification-mismatch")
                report["gpu_qualification_sha256"] = "e" * 64
                context["gpu_qualification_sha256"] = "e" * 64
                report["owner"]["reserve"]["gpu_free_mib"] = 0
                self.assert_held(report, context, "insufficient-gpu")
                report["resources"]["gpu_free_mib"] = measured(1024)
                self.assertEqual(check(report, context)["result"], "consistent")

    def test_runner_context_is_independent_of_its_scope_and_generation_claim(self):
        for field, reason in (("runner_ref", "wrong-runner"), ("generation", "wrong-generation"),
                              ("profile_sha256", "wrong-profile"), ("scratch_ref", "wrong-scratch")):
            with self.subTest(field=field):
                report, context = fixtures()
                context["binding"][field] = "e" * len(context["binding"][field])
                self.assert_held(report, context, reason)
        for scope in ("host", "sandbox"):
            report, context = fixtures()
            report["scope"] = scope
            self.assert_held(report, context, "runner-scope-unverified")

    def test_availability_has_a_freshness_boundary_per_sample(self):
        report, context = fixtures()
        context["as_of"] = NOW + MAX_AGE_SECONDS
        self.assertEqual(check(report, context)["result"], "consistent")
        context["as_of"] += 1
        self.assert_held(report, context, "cpu-stale")
        context["as_of"] = NOW
        report["resources"]["scratch_bytes"] = measured(10000, NOW - MAX_AGE_SECONDS - 1)
        self.assert_held(report, context, "scratch-stale")
        report["resources"]["scratch_bytes"] = measured(10000, NOW + 1)
        self.assert_held(report, context, "scratch-from-future")

    def test_busy_expired_and_unknown_owner_are_distinct(self):
        report, context = fixtures()
        report["owner"]["state"] = "busy"
        self.assert_held(report, context, "owner-busy")
        report["owner"]["expires_at"] = NOW
        self.assert_held(report, context, "owner-decision-not-current")
        report["owner"]["state"] = "unknown"
        report["owner"]["expires_at"] = NOW + 300
        self.assert_held(report, context, "owner-unknown")

    def test_scratch_reserve_and_unavailable_capacity_remain_distinct(self):
        report, context = fixtures()
        report["resources"]["scratch_bytes"] = measured(5000)
        self.assertEqual(check(report, context)["result"], "consistent")
        for available in (4999, 0):
            report["resources"]["scratch_bytes"] = measured(available)
            self.assert_held(report, context, "insufficient-scratch")
        report["resources"]["scratch_bytes"] = {"state": "unavailable", "observed_at": NOW,
                                                "reason": "visibility-denied"}
        self.assert_held(report, context, "scratch-unavailable")
        report["resources"]["scratch_bytes"] = measured(5000)
        report["owner"]["reserve"]["scratch_bytes"] = None
        self.assert_held(report, context, "scratch-reserve-unknown")

    def test_pressure_metric_window_and_threshold_are_explicit(self):
        report, context = fixtures()
        pressure = report["resources"]["cpu_pressure"]["value"]
        pressure["basis_points"] = 501
        self.assert_held(report, context, "cpu-pressure-high")
        context["cpu_pressure"]["metric"] = "cpu-utilization"
        self.assert_held(report, context, "cpu-pressure-metric-mismatch")
        context["cpu_pressure"]["metric"] = "psi-cpu-some"
        pressure["window_seconds"] = 11
        self.assert_held(report, context, "cpu-pressure-window-mismatch")
        pressure["window_seconds"] = 0
        with self.assertRaisesRegex(ValueError, "Invalid capacity report"):
            check(report, context)

    def test_required_route_is_separate_from_authenticated_or_installed_capability(self):
        report, context = fixtures()
        context["required_route"] = {"route_ref": "f" * 32, "receipt_sha256": "2" * 64}
        self.assert_held(report, context, "required-route-missing")
        report["route"] = {"route_ref": "1" * 32, "observed_at": NOW - 15, "expires_at": NOW + 15,
                           "state": "consented", "receipt_sha256": None}
        self.assert_held(report, context, "required-route-mismatch")
        report["route"]["route_ref"] = "f" * 32
        self.assert_held(report, context, "required-route-unverified")
        report["route"]["state"] = "verified"
        self.assert_held(report, context, "required-route-unverified")
        report["route"]["receipt_sha256"] = "1" * 64
        self.assert_held(report, context, "required-route-receipt-mismatch")
        report["route"]["receipt_sha256"] = "2" * 64
        self.assertEqual(check(report, context)["result"], "consistent")
        context["as_of"] = NOW + 15
        self.assert_held(report, context, "required-route-not-current")

    def test_invalid_shape_cannot_add_authority_or_hide_unavailable_zero(self):
        for change in (
            lambda report: report.update(authority="dispatch"),
            lambda report: report.update(schema=True),
            lambda report: report["binding"].update(runner_ref="a" * 32 + "\n"),
            lambda report: report["resources"]["gpu_free_mib"].update(value=0),
            lambda report: report["resources"]["memory_mib"].update(value=True),
            lambda report: report["resources"]["cpu_millicores"].update(value=-1),
        ):
            report, context = fixtures()
            change(report)
            with self.assertRaisesRegex(ValueError, "Invalid capacity report"):
                check(report, context)

    def test_cli_returns_safe_json_for_consistent_held_and_invalid_input(self):
        report, context = fixtures()
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "report.json"
            context_path = Path(tmp) / "context.json"
            context_path.write_text(json.dumps(context), encoding="utf-8")
            command = [sys.executable, "-B", str(REPO / "scripts/capacity_report.py"),
                       str(report_path), str(context_path)]
            for code, contents, reason in (
                (0, json.dumps(report), None),
                (1, json.dumps(dict(report, scope="sandbox")), "runner-scope-unverified"),
                (2, '{"schema":1,"schema":1,"private":"hidden-fixture-value"}', "invalid-input"),
                (2, " " * 65537, "invalid-input"),
            ):
                with self.subTest(code=code, reason=reason):
                    report_path.write_text(contents, encoding="utf-8")
                    process = subprocess.run(command, capture_output=True, text=True, timeout=5)
                    self.assertEqual(process.returncode, code)
                    self.assertEqual(json.loads(process.stdout)["reason"], reason)
                    self.assertEqual(json.loads(process.stdout)["authority"], "none")
                    self.assertNotIn("hidden-fixture-value", process.stdout + process.stderr)
                    self.assertNotIn(tmp, process.stdout + process.stderr)
