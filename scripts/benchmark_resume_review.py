"""Compare a pinned benchmark plan and checkpoint without resuming work."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys


SHA256 = re.compile(r"[0-9a-f]{64}")
LIMIT = 4096
BACKENDS = ("cuda", "vulkan")
STATES = ("not-attempted", "held", "in-progress", "complete", "unknown")
CLOSURE = ("clear", "busy", "unknown")


class Invalid(ValueError):
    """A redacted input reason."""


def digest_shape(value):
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def unique_fields(items):
    result = {}
    for key, value in items:
        if key in result:
            raise Invalid("duplicate-field")
        result[key] = value
    return result


def read_pinned(path, expected):
    if not digest_shape(expected):
        raise Invalid("invalid-pin")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
                raise Invalid("unsafe-or-oversized-input")
            body = stream.read(LIMIT + 1)
    except OSError:
        raise Invalid("input-unavailable") from None
    if len(body) > LIMIT:
        raise Invalid("unsafe-or-oversized-input")
    if not hmac.compare_digest(hashlib.sha256(body).hexdigest(), expected):
        raise Invalid("pin-mismatch")
    try:
        return json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    except Invalid:
        raise
    except (ValueError, RecursionError):
        raise Invalid("invalid-json") from None


def validate(record, kind, fields):
    expected = {"schema", "kind", *fields}
    if (not isinstance(record, dict) or record.keys() != expected
            or type(record["schema"]) is not int or record["schema"] != 1 or record["kind"] != kind):
        raise Invalid("unexpected-record")


def review(plan, plan_sha256, checkpoint):
    validate(plan, "benchmark-resume-plan", ("backend", "case_sha256", "setup_sha256"))
    if plan["backend"] not in BACKENDS or not all(digest_shape(plan[key]) for key in ("case_sha256", "setup_sha256")):
        raise Invalid("invalid-plan")
    validate(checkpoint, "benchmark-resume-checkpoint", ("plan_sha256", "state", "closure", "result_sha256"))
    state, closure, result = (checkpoint[key] for key in ("state", "closure", "result_sha256"))
    if (not digest_shape(checkpoint["plan_sha256"]) or state not in STATES or closure not in CLOSURE
            or (not digest_shape(result) if state == "complete" else result is not None)):
        raise Invalid("invalid-checkpoint")
    if not hmac.compare_digest(checkpoint["plan_sha256"], plan_sha256):
        return "hold", "plan-mismatch"
    if closure != "clear" or state in ("in-progress", "unknown"):
        return "reconcile", "prior-attempt-unresolved"
    if state == "complete":
        return "check-receipt", "reported-complete"
    if state == "held":
        return "attended-review", "reported-held"
    return "attended-review", "reported-not-attempted"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--checkpoint-sha256", required=True)
    args = parser.parse_args()
    try:
        if sys.platform != "linux":
            raise Invalid("linux-required")
        plan = read_pinned(args.plan, args.plan_sha256)
        checkpoint = read_pinned(args.checkpoint, args.checkpoint_sha256)
        decision, reason = review(plan, args.plan_sha256, checkpoint)
    except Invalid as exc:
        decision, reason = "invalid", str(exc)
    print(json.dumps({"schema": 1, "mode": "review-only", "authority": "none",
                      "decision": decision, "reason": reason, "current_readiness": "unverified"}, sort_keys=True))
    return {"invalid": 2, "hold": 1, "reconcile": 1, "check-receipt": 0, "attended-review": 0}[decision]


if __name__ == "__main__":
    sys.exit(main())
