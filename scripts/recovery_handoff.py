"""Evaluate a redacted recovery record offline and emit a plan only."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

UNITS = {
    "user-coordinator": ("user", "patterstage-coordinator.service"),
    "coordinator": ("system", "patterstage.service"),
}
MAX_EVIDENCE_AGE = 120
MAX_SESSION_CAPTURE_SKEW = 30
MAX_APPROVAL_AGE = 300
MAX_PACKET_BYTES = 16384
IDENTITY = re.compile(r"[a-z][a-z0-9-]{0,31}")
BOOT_ID = re.compile(r"[a-f0-9]{32}")
SHA256 = re.compile(r"[a-f0-9]{64}")


def object_fields(record, keys, label):
    if not isinstance(record, dict) or set(record) != set(keys.split()):
        raise ValueError(f"invalid {label} fields")


def one_of(value, choices, label):
    if not isinstance(value, str) or value not in choices.split():
        raise ValueError(f"invalid {label}")


def matches(value, pattern, label, optional=False):
    if optional and value is None:
        return
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"invalid {label}")


def timestamp(value, label):
    if type(value) is not int or not 0 < value < 2**53:
        raise ValueError(f"invalid {label} timestamp")


def validate(evidence):
    schema = evidence.get("schema") if isinstance(evidence, dict) else None
    if type(schema) is not int or schema not in (1, 2):
        raise ValueError("unsupported recovery schema")
    fields = "schema observed_at host boot service attempt approval"
    object_fields(evidence, fields + (" graphical_session" if schema == 2 else ""), "evidence")
    timestamp(evidence["observed_at"], "evidence")
    matches(evidence["host"], IDENTITY, "host alias")
    boot, service, attempt, approval = (evidence[k] for k in ("boot", "service", "attempt", "approval"))

    object_fields(boot, "stage generation mounts", "boot")
    one_of(boot["stage"], "firmware locked userspace unknown", "boot stage")
    matches(boot["generation"], BOOT_ID, "boot generation", optional=True)
    one_of(boot["mounts"], "verified wrong unknown", "mounts evidence")

    session = evidence.get("graphical_session")
    if session is not None:
        object_fields(session, "source state boot_generation observed_at", "graphical session")
        one_of(session["source"], "secure-compositor session-manager", "graphical session source")
        states = "locked unlocked" if session["source"] == "secure-compositor" else "absent"
        one_of(session["state"], states, "graphical session state")
        matches(session["boot_generation"], BOOT_ID, "session boot generation")
        timestamp(session["observed_at"], "graphical session")

    object_fields(service, "target scope definition revision desired state health return work manager", "service")
    one_of(service["target"], "user-coordinator coordinator", "logical service")
    one_of(service["scope"], "user system unknown", "service scope")
    one_of(service["definition"], "verified changed unknown", "unit definition evidence")
    matches(service["revision"], SHA256, "service revision", optional=True)
    one_of(service["desired"], "running stopped unknown", "desired service state")
    one_of(service["state"], "active failed inactive starting unknown", "service state")
    one_of(service["health"], "ready failed unknown", "local health")
    one_of(service["return"], "verified unavailable unknown", "authenticated return")
    one_of(service["work"], "drained running unknown", "active work evidence")
    one_of(service["manager"], "owner-ready admin-ready unconfigured unknown", "manager evidence")

    object_fields(attempt, "request_id lookup outstanding", "attempt")
    matches(attempt["request_id"], BOOT_ID, "attempt ID", optional=True)
    one_of(attempt["lookup"], "new reserved finished unknown", "request lookup")
    one_of(attempt["outstanding"], "none pending unknown", "outstanding operation evidence")

    if approval is not None:
        object_fields(approval, "action request_id host boot_generation target revision issued_at expires_at grant", "approval")
        one_of(approval["action"], "restart_service", "approved action")
        matches(approval["request_id"], BOOT_ID, "approval request ID")
        matches(approval["host"], IDENTITY, "approval host alias")
        matches(approval["boot_generation"], BOOT_ID, "approval boot generation")
        one_of(approval["target"], "user-coordinator coordinator", "approved logical service")
        matches(approval["revision"], SHA256, "approved service revision")
        timestamp(approval["issued_at"], "approval issue")
        timestamp(approval["expires_at"], "approval expiry")
        one_of(approval["grant"], "active revoked unknown", "grant state")


def read_packet(path):
    # The schema accepts no raw command, path, user identity or secret.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("evidence must be a local regular file")
        body = stream.read(MAX_PACKET_BYTES + 1)
    if len(body) > MAX_PACKET_BYTES:
        raise ValueError("evidence exceeds its byte limit")

    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate evidence field")
        return fields

    try:
        return json.loads(body, object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("invalid evidence JSON") from None


def result(decision, reason, handoff=None):
    output = {"schema": 1, "mode": "plan-only", "decision": decision, "reason": reason}
    if handoff:
        output["handoff"] = handoff
    return output


def graphical_session(evidence, now):
    """Project only matched, fresh session evidence from a validated packet."""
    session, boot = evidence["graphical_session"], evidence["boot"]
    observed = evidence["observed_at"]
    if (session is None or boot["stage"] != "userspace" or boot["generation"] != session["boot_generation"]
            or not 0 <= now - session["observed_at"] <= MAX_EVIDENCE_AGE
            or not 0 <= now - observed <= MAX_EVIDENCE_AGE
            or not 0 <= observed - session["observed_at"] <= MAX_SESSION_CAPTURE_SKEW):
        return "unknown"
    return session["state"]


def evaluate(evidence, now):
    validate(evidence)
    plan = evaluate_service(evidence, now)
    if evidence["schema"] == 2:
        plan.update(schema=2, graphical_session=graphical_session(evidence, now))
    return plan


def compare_boot(previous, current, now):
    """Compare validated observations without attributing a boot to a request."""
    if previous["host"] != current["host"]:
        return {"state": "unverified", "reason": "host aliases differ"}
    if not 0 <= now - current["observed_at"] <= MAX_EVIDENCE_AGE:
        return {"state": "unverified", "reason": "current observation is stale or future-dated"}
    if previous["observed_at"] >= current["observed_at"]:
        return {"state": "unverified", "reason": "baseline must predate the current observation"}
    before, after = previous["boot"], current["boot"]
    if any(boot["stage"] != "userspace" or boot["generation"] is None or boot["mounts"] != "verified"
           for boot in (before, after)):
        return {"state": "unverified", "reason": "post-unlock boot generation or verified mounts are missing"}
    if before["generation"] == after["generation"]:
        return {"state": "same-generation", "reason": "both observations report the same boot generation"}
    return {"state": "changed-generation", "reason": "observations report different boot generations"}


def evaluate_service(evidence, now):
    boot, service, attempt, approval = (evidence[k] for k in ("boot", "service", "attempt", "approval"))
    observed = evidence["observed_at"]
    if not 0 <= now - observed <= MAX_EVIDENCE_AGE:
        return result("blocked", "evidence is stale or future-dated")
    if boot["stage"] in ("firmware", "locked"):
        return result("attended-required", "firmware selection or disk unlock needs the local recovery path")
    if boot["stage"] != "userspace" or boot["generation"] is None:
        return result("blocked", "post-unlock userspace and current boot generation are unverified")
    if boot["mounts"] == "wrong":
        return result("blocked", "observed mounts differ from the reviewed root or service data mounts")
    if boot["mounts"] != "verified":
        return result("blocked", "expected root and service data mounts are unverified")
    scope, unit = UNITS[service["target"]]
    if service["scope"] != scope or service["definition"] != "verified" or not service["revision"]:
        return result("blocked", "effective unit, manager scope or exact release is unverified")
    lookup, request_id = attempt["lookup"], attempt["request_id"]
    if attempt["outstanding"] != "none" or lookup == "reserved":
        return result("reconcile", "an operation may already be in progress; reconcile its original request")
    if (request_id is not None and lookup == "unknown") or (request_id is None and lookup == "finished"):
        return result("reconcile", "the recorded request outcome or identity is unverified")
    if service["desired"] == "unknown":
        return result("blocked", "the desired service state is unverified")
    if service["desired"] == "stopped":
        if (service["state"] == "inactive" and service["health"] != "ready"
                and service["return"] != "verified" and service["work"] != "running"):
            return result("stopped", "the recorded desired state is stopped and the service is inactive")
        return result("blocked", "service observations conflict with the recorded stop")
    if service["state"] == "inactive":
        return result("blocked", "the service is inactive while the recorded desired state is running")
    if service["state"] == "active" and service["health"] == "ready":
        if service["return"] == "verified":
            return result("available", "local health and authenticated return were observed")
        return result("check-connectivity", "local health passed; verify authorized transport independently")
    if service["state"] != "failed" or service["health"] != "failed":
        return result("blocked", "a failed and still-desired service with confirmed failing health is required")
    if service["work"] != "drained":
        return result("blocked", "active work was not independently confirmed drained")
    if not approval or approval["grant"] != "active":
        return result("blocked", "an active, revocable restart approval is required")
    issued, expires = approval["issued_at"], approval["expires_at"]
    if not issued <= observed <= now < expires or expires - issued > MAX_APPROVAL_AGE:
        return result("blocked", "approval is expired, future-dated or outside its bounded validity")
    expected = (evidence["host"], boot["generation"], service["target"], service["revision"])
    approved = tuple(approval[k] for k in ("host", "boot_generation", "target", "revision"))
    if approved != expected:
        return result("blocked", "approval does not match this host, boot, service and revision")
    if attempt["request_id"] != approval["request_id"] or attempt["lookup"] != "new":
        return result("reconcile", "the exact approved request is not confirmed unused")
    access = "owner-ready" if scope == "user" else "admin-ready"
    if service["manager"] != access:
        return result("blocked", "user manager access or bounded administrator setup is unverified")
    return result("handoff-ready", "review and recheck before any execution", {
        "action": approval["action"], "scope": scope, "unit": unit,
        "host": approval["host"], "boot_generation": approval["boot_generation"],
        "revision": approval["revision"], "request_id": approval["request_id"],
        "expires_at": expires,
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan",))
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--previous-evidence", type=Path, help="earlier recovery packet for boot comparison only")
    args = parser.parse_args(argv)
    try:
        current = read_packet(args.evidence)
        now = int(time.time())
        output = evaluate(current, now)
        if args.previous_evidence is not None:
            previous = read_packet(args.previous_evidence)
            validate(previous)
            output["boot_comparison"] = compare_boot(previous, current, now)
    except (OSError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "evidence file could not be read safely"
        print(json.dumps(result("invalid", reason), sort_keys=True))
        return 2
    print(json.dumps(output, sort_keys=True))
    return 0 if output["decision"] in ("available", "handoff-ready") else 1


if __name__ == "__main__":
    sys.exit(main())
