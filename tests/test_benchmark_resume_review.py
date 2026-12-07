"""Run the local benchmark resume review CLI using only synthetic records."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/benchmark_resume_review.py"


@unittest.skipUnless(sys.platform == "linux", "Linux no-follow reads")
class ResumeReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.plan_path = self.root / "plan.json"
        self.checkpoint_path = self.root / "checkpoint.json"
        self.plan = {"schema": 1, "kind": "benchmark-resume-plan", "backend": "vulkan",
                     "case_sha256": "a" * 64, "setup_sha256": "b" * 64}
        self.plan_pin = self.write(self.plan_path, self.plan)
        self.checkpoint = {"schema": 1, "kind": "benchmark-resume-checkpoint",
                           "plan_sha256": self.plan_pin, "state": "held", "closure": "clear", "result_sha256": None}

    @staticmethod
    def write(path, value):
        body = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode()
        path.write_bytes(body)
        return hashlib.sha256(body).hexdigest()

    def run_review(self, code, decision, reason, *, checkpoint_pin=None, checkpoint_path=None):
        if checkpoint_pin is None:
            checkpoint_pin = self.write(self.checkpoint_path, self.checkpoint)
        args = [sys.executable, "-I", "-B", str(SCRIPT), "--plan", str(self.plan_path),
                "--plan-sha256", self.plan_pin, "--checkpoint", str(checkpoint_path or self.checkpoint_path),
                "--checkpoint-sha256", checkpoint_pin]
        call = subprocess.run(args, text=True, capture_output=True, timeout=5,
                              env={"HOME": str(self.root), "PATH": str(self.root), "LC_ALL": "C"})
        self.assertEqual((call.returncode, call.stderr), (code, ""))
        self.assertEqual(json.loads(call.stdout), {"schema": 1, "mode": "review-only", "authority": "none",
                                                    "decision": decision, "reason": reason, "current_readiness": "unverified"})
        self.assertNotIn(str(self.root), call.stdout)
        self.assertNotIn(self.plan_pin, call.stdout)

    def test_exact_held_and_not_attempted_require_attended_review(self):
        self.run_review(0, "attended-review", "reported-held")
        self.checkpoint["state"] = "not-attempted"
        self.run_review(0, "attended-review", "reported-not-attempted")
        self.assertEqual({p.name for p in self.root.iterdir()}, {"plan.json", "checkpoint.json"})

    def test_completed_case_checks_prior_receipt_instead_of_retrying(self):
        self.checkpoint.update(state="complete", result_sha256="c" * 64)
        self.run_review(0, "check-receipt", "reported-complete")
        self.checkpoint["closure"] = "unknown"
        self.run_review(1, "reconcile", "prior-attempt-unresolved")

    def test_busy_unknown_and_in_progress_hold_for_reconciliation(self):
        for state, closure in (("held", "busy"), ("held", "unknown"), ("in-progress", "clear"), ("unknown", "clear")):
            with self.subTest(state=state, closure=closure):
                self.checkpoint.update(state=state, closure=closure)
                self.run_review(1, "reconcile", "prior-attempt-unresolved")

    def test_changed_setup_and_backend_invalidate_old_checkpoint(self):
        for changes in ({"setup_sha256": "d" * 64}, {"backend": "cuda"}, {"case_sha256": "e" * 64}):
            with self.subTest(changes=changes):
                self.plan_pin = self.write(self.plan_path, dict(self.plan, **changes))
                self.run_review(1, "hold", "plan-mismatch")

    def test_altered_checkpoint_fails_its_independent_pin(self):
        pin = self.write(self.checkpoint_path, self.checkpoint)
        self.write(self.checkpoint_path, dict(self.checkpoint, closure="unknown"))
        self.run_review(2, "invalid", "pin-mismatch", checkpoint_pin=pin)

    def test_wrong_schema_duplicate_and_raw_fields_are_invalid(self):
        pin = self.write(self.checkpoint_path, b'{"schema":1,"schema":1}')
        self.run_review(2, "invalid", "duplicate-field", checkpoint_pin=pin)
        self.checkpoint["schema"] = True
        self.run_review(2, "invalid", "unexpected-record")
        self.checkpoint.update(schema=1, command="private-operator-detail")
        self.run_review(2, "invalid", "unexpected-record")

    def test_result_claim_must_match_checkpoint_state(self):
        self.checkpoint["state"] = "complete"
        self.run_review(2, "invalid", "invalid-checkpoint")
        self.checkpoint.update(state="held", result_sha256="c" * 64)
        self.run_review(2, "invalid", "invalid-checkpoint")

    def test_symlink_fifo_and_oversize_never_yield_a_handoff(self):
        pin = self.write(self.checkpoint_path, self.checkpoint)
        alias = self.root / "alias"
        alias.symlink_to(self.checkpoint_path)
        self.run_review(2, "invalid", "input-unavailable", checkpoint_pin=pin, checkpoint_path=alias)
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        self.run_review(2, "invalid", "unsafe-or-oversized-input", checkpoint_pin=pin, checkpoint_path=fifo)
        pin = self.write(self.checkpoint_path, b"x" * 4097)
        self.run_review(2, "invalid", "unsafe-or-oversized-input", checkpoint_pin=pin)


if __name__ == "__main__":
    unittest.main()
