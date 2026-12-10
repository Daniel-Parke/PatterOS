"""Validate supplied capacity observations without collecting or authorizing anything."""

import argparse
import json
from pathlib import Path
import re

from capacity_validation import LAST_SECOND, closed, enum, integer, matches, read_report


MAX_AGE_SECONDS = 60
MAX_BYTES = 2**53 - 1
RESOURCE_LIMITS = {
    "cpu_millicores": 65536 * 1000,
    "memory_mib": 2**32,
    "scratch_bytes": MAX_BYTES,
    "gpu_free_mib": 2**24,
}
CLOCK = integer(LAST_SECOND, 1)
METRIC = enum("psi-cpu-some", "cpu-utilization")
REASONS = {
    "unavailable": ("visibility-denied", "not-observed", "probe-failed"),
    "unsupported": ("not-supported",),
    "absent": ("not-present",),
}


def opaque(length):
    return {"type": "string", "minLength": length, "maxLength": length, "pattern": f"^[0-9a-f]{{{length}}}$"}


def observation(value):
    return {"oneOf": [
        closed(state=enum("measured"), observed_at=CLOCK, value=value),
        *(closed(state=enum(status), observed_at=CLOCK, reason=enum(*reasons))
          for status, reasons in REASONS.items()),
    ]}


def capacity_schema():
    binding = closed(runner_ref=opaque(32), generation=opaque(32), profile_sha256=opaque(64), scratch_ref=opaque(32))
    budgets = {key: integer(limit, nullable=True) for key, limit in RESOURCE_LIMITS.items()}
    route = closed(
        route_ref=opaque(32), observed_at=CLOCK, expires_at=CLOCK,
        state=enum("installed", "configured", "consented", "verified", "unavailable"),
        receipt_sha256={"oneOf": [opaque(64), enum(None)]},
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "PatterOS capacity report v1",
        "$defs": {"context": closed(
            as_of=CLOCK, binding=binding, required=closed(**{
                key: integer(limit, 1, nullable=(key == "gpu_free_mib")) for key, limit in RESOURCE_LIMITS.items()
            }),
            cpu_pressure=closed(metric=METRIC, max_basis_points=integer(10000), window_seconds=integer(60, 1)),
            gpu_qualification_sha256={"oneOf": [opaque(64), enum(None)]},
            required_route={"oneOf": [closed(route_ref=opaque(32), receipt_sha256=opaque(64)), enum(None)]},
        )},
        **closed(
            schema=enum(1), kind=enum("capacity-report"), platform=enum("linux", "windows"),
            scope=enum("runner", "host", "sandbox"), binding=binding,
            resources=closed(
                **{key: observation(integer(limit)) for key, limit in RESOURCE_LIMITS.items()},
                cpu_pressure=observation(closed(
                    metric=METRIC, basis_points=integer(10000), window_seconds=integer(60, 1),
                )),
            ),
            gpu_qualification_sha256={"oneOf": [opaque(64), enum(None)]},
            owner=closed(state=enum("available", "busy", "unknown"), observed_at=CLOCK, expires_at=CLOCK,
                         reserve=closed(**budgets)),
            route={"oneOf": [route, enum(None)]},
        ),
    }


def matches_shape(value, schema):
    if "oneOf" in schema:
        return sum(matches_shape(value, option) for option in schema["oneOf"]) == 1
    if schema.get("type") == "object":
        fields = schema["properties"]
        return isinstance(value, dict) and value.keys() == fields.keys() and all(
            matches_shape(value[key], field) for key, field in fields.items()
        )
    if schema.get("type") == "string":
        return isinstance(value, str) and schema["minLength"] <= len(value) <= schema["maxLength"] and (
            re.fullmatch(schema["pattern"], value) is not None
        )
    return matches(value, schema, {})


def observation_hold(sample, now, name):
    if sample["observed_at"] > now:
        return f"{name}-from-future"
    if now - sample["observed_at"] > MAX_AGE_SECONDS:
        return f"{name}-stale"
    if sample["state"] != "measured":
        return f"{name}-{sample['state']}"
    return None


def hold_reason(report, context):
    now = context["as_of"]
    for key, reason in (("runner_ref", "wrong-runner"), ("generation", "wrong-generation"),
                        ("profile_sha256", "wrong-profile"), ("scratch_ref", "wrong-scratch")):
        if report["binding"][key] != context["binding"][key]:
            return reason
    if report["scope"] != "runner":
        return "runner-scope-unverified"

    owner = report["owner"]
    if not owner["observed_at"] <= now < owner["expires_at"]:
        return "owner-decision-not-current"
    if owner["state"] != "available":
        return f"owner-{owner['state']}"

    resources = report["resources"]
    for metric, name in (("cpu_millicores", "cpu"), ("memory_mib", "memory"),
                         ("scratch_bytes", "scratch"), ("gpu_free_mib", "gpu")):
        required = context["required"][metric]
        if required is None:
            continue
        sample = resources[metric]
        reason = observation_hold(sample, now, name)
        if reason:
            return reason
        if metric == "gpu_free_mib":
            expected = context["gpu_qualification_sha256"]
            if expected is None or report["gpu_qualification_sha256"] != expected:
                return "gpu-qualification-mismatch"
        reserve = owner["reserve"][metric]
        if reserve is None:
            return f"{name}-reserve-unknown"
        if sample["value"] < required + reserve:
            return f"insufficient-{name}"

    pressure = resources["cpu_pressure"]
    reason = observation_hold(pressure, now, "cpu-pressure")
    if reason:
        return reason
    if pressure["value"]["metric"] != context["cpu_pressure"]["metric"]:
        return "cpu-pressure-metric-mismatch"
    if pressure["value"]["window_seconds"] != context["cpu_pressure"]["window_seconds"]:
        return "cpu-pressure-window-mismatch"
    if pressure["value"]["basis_points"] > context["cpu_pressure"]["max_basis_points"]:
        return "cpu-pressure-high"

    required_route = context["required_route"]
    if required_route is not None:
        route = report["route"]
        if route is None:
            return "required-route-missing"
        if route["route_ref"] != required_route["route_ref"]:
            return "required-route-mismatch"
        if not route["observed_at"] <= now < route["expires_at"]:
            return "required-route-not-current"
        if route["state"] != "verified" or route["receipt_sha256"] is None:
            return "required-route-unverified"
        if route["receipt_sha256"] != required_route["receipt_sha256"]:
            return "required-route-receipt-mismatch"
    return None


def check(report, context):
    schema = capacity_schema()
    if not matches_shape(report, schema):
        raise ValueError("Invalid capacity report.")
    if not matches_shape(context, schema["$defs"]["context"]):
        raise ValueError("Invalid capacity check context.")
    reason = hold_reason(report, context)
    return {"schema": 1, "mode": "evidence-only", "result": "held" if reason else "consistent",
            "reason": reason, "authority": "none"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("context", type=Path)
    args = parser.parse_args()
    try:
        result = check(read_report(args.report), read_report(args.context))
    except (OSError, ValueError, RecursionError):
        print(json.dumps({"schema": 1, "mode": "evidence-only", "result": "invalid",
                          "reason": "invalid-input", "authority": "none"}))
        return 2
    print(json.dumps(result))
    return int(result["result"] == "held")


if __name__ == "__main__":
    raise SystemExit(main())
