"""Behavioral checks for development handoffs, using isolated synthetic files."""
import importlib.util
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "dev_harness.py"
spec = importlib.util.spec_from_file_location("dev_harness", MODULE_PATH)
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


class DevelopmentHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.folder = self.root / "workspace" / "case"
        self.folder.mkdir(parents=True)
        (self.root / "test_example.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertEqual(2 + 2, 4)\n", encoding="utf-8")
        self.spec = {"schema_version": 1, "request": "synthetic case", "writer": "writer",
                     "files": ["test_example.py"], "checks": [{"id": "EXAMPLE", "test_file": "test_example.py"}]}
        self.state = dev.initialize(self.root, self.folder, self.spec)
        for name in ["plan.md", "change.md", "review.md", "docs-update.md"]:
            (self.folder / name).write_text("Actual synthetic handoff evidence.\n", encoding="utf-8")

    def move(self, action, reason=None):
        self.state = dev.transition(self.root, self.folder, self.state, action, reason)
        return self.state

    def test_extension_inherits_bound_parent_repairs_without_reset(self):
        self.state["repairs"] = 1
        dev.save(self.folder, self.state, "synthetic previous repair")
        extension = self.root / "workspace/extension"; extension.mkdir()
        spec = {**self.spec, "parent_run": "workspace/case", "inherited_repairs": 1}
        state = dev.initialize(self.root, extension, spec)
        self.assertEqual(state["repairs"], 1)
        for inherited in (0, True, 3):
            other = self.root / f"workspace/bad-{inherited}"; other.mkdir()
            with self.assertRaises(dev.ContractError):
                dev.initialize(self.root, other, {**spec, "inherited_repairs": inherited})
        for index, parent in enumerate(("../outside", "workspace/self", True)):
            other = self.root / ("workspace/self" if index == 1 else f"workspace/bad-parent-{index}")
            other.mkdir()
            if index == 1:
                (other / "dev-state.json").write_text(json.dumps(self.state))
            with self.assertRaises(dev.ContractError):
                dev.initialize(self.root, other, {**spec, "parent_run": parent})
        exhausted = self.root / "workspace/exhausted"; exhausted.mkdir()
        self.state["repairs"] = 2
        dev.save(self.folder, self.state, "synthetic exhausted parent")
        with self.assertRaises(dev.ContractError):
            dev.initialize(self.root, exhausted, {**spec, "inherited_repairs": 2})
        with self.assertRaises(dev.ContractError):
            dev.initialize(self.root, extension, {**spec, "parent_run": "../outside"})

    def blocked_and_approval(self):
        self.candidate()
        self.state["phase"] = "blocked"
        self.state["repairs"] = 2
        approval = {"schema_version": 1, "approval_id": "synthetic-extra-10", "approver": "user",
                    "raw_request": "Synthetic explicit extra ten repairs.", "run": "workspace/case",
                    "previous_candidate_id": self.state["candidate"]["id"], "previous_repairs": 2,
                    "additional_repairs": 10, "new_total_repair_limit": 12,
                    "remaining_before_resume": 10, "first_authorized_repair_reserved": 3}
        return approval

    def grant(self, approval, *, state=None, expected_hash=None):
        path = self.folder / "additional-approval.json"
        path.write_text(json.dumps(approval), encoding="utf-8")
        return dev.grant_repairs(self.root, self.folder, self.state if state is None else state,
            "workspace/case/additional-approval.json", expected_hash or dev.digest(path.read_bytes()))

    def test_explicit_bound_grant_preserves_history_and_continues_repair_three(self):
        approval = self.blocked_and_approval()
        before = copy.deepcopy(self.state)
        self.state = self.grant(approval)
        self.assertEqual((self.state["repairs"], dev.repair_limit(self.state), self.state["phase"]), (2, 12, "repair"))
        self.assertEqual(self.state["history"][:-1], before["history"])
        self.assertEqual(self.state["repair_grants"][0]["previous_candidate"], before["candidate"])
        self.move("repair", "Synthetic new read-only hashing hypothesis")
        self.assertEqual((self.state["repairs"], self.state["phase"]), (3, "implementation"))
        self.move("candidate"); self.move("verify")
        self.assertEqual(self.state["phase"], "review")
        self.move("invalidate", "Synthetic new failure")
        self.move("repair", "Synthetic fourth repair")
        self.assertEqual(self.state["repairs"], 4)
        self.assertEqual(dev.repair_limit(before), 2)

    def test_grant_rejects_wrong_binding_counts_digest_and_replay(self):
        approval = self.blocked_and_approval()
        baseline = copy.deepcopy(self.state)
        cases = [("run", "workspace/other"), ("previous_candidate_id", "0" * 64),
                 ("previous_repairs", 1), ("previous_repairs", True), ("additional_repairs", 0),
                 ("additional_repairs", -1), ("additional_repairs", True), ("new_total_repair_limit", 13),
                 ("remaining_before_resume", 9), ("first_authorized_repair_reserved", 4), ("approver", "tool")]
        for key, value in cases:
            state = copy.deepcopy(baseline)
            with self.subTest(key=key, value=value), self.assertRaises(dev.ContractError):
                self.grant({**approval, key: value}, state=state)
            self.assertEqual(state, baseline)
        with self.assertRaises(dev.ContractError):
            self.grant(approval, state=copy.deepcopy(baseline), expected_hash="0" * 64)
        self.state = self.grant(approval)
        with self.assertRaises(dev.ContractError): self.grant(approval)
        replay = copy.deepcopy(baseline)
        replay["repair_grants"] = copy.deepcopy(self.state["repair_grants"])
        with self.assertRaises(dev.ContractError): self.grant(approval, state=replay)

    def test_grant_rejects_nonrun_duplicate_and_pregrant_product_edits(self):
        approval = self.blocked_and_approval()
        path = self.root / "outside-approval.json"
        path.write_text(json.dumps(approval))
        with self.assertRaises(dev.ContractError):
            dev.grant_repairs(self.root, self.folder, self.state, "outside-approval.json", dev.digest(path.read_bytes()))
        path = self.folder / "duplicate.json"
        path.write_text('{"schema_version":1,"schema_version":1}')
        with self.assertRaises(dev.ContractError):
            dev.grant_repairs(self.root, self.folder, self.state, "workspace/case/duplicate.json", dev.digest(path.read_bytes()))
        source = self.root / "test_example.py"
        source.write_text(source.read_text() + "\n# Changed before recorded repair\n")
        with self.assertRaises(dev.ContractError): self.grant(approval)

    def candidate(self):
        self.move("plan")
        self.move("candidate")

    def review_record(self, verdict="pass", reviewer="independent", candidate=None):
        (self.folder / "review.json").write_text(json.dumps({"schema_version": 1, "reviewer": reviewer,
            "verdict": verdict, "candidate_id": candidate or self.state["candidate"]["id"]}), encoding="utf-8")

    def passed(self):
        self.candidate()
        self.move("verify")
        self.assertEqual(self.state["phase"], "review")

    def test_actual_python_check_reaches_external_review_then_docs_and_user_wait(self):
        self.passed()
        receipt = self.state["verifications"][-1]["checks"][0]
        self.assertEqual((receipt["exit_code"], receipt["tests"]), (0, 1))
        self.review_record()  # Synthetic review only: real independent review is outside this test.
        self.move("review")
        self.move("document")
        self.assertEqual(self.state["phase"], "awaiting_user")
        self.assertEqual(self.state["repairs"], 0)

    def test_failed_check_returns_to_writer_and_actual_changed_test_passes(self):
        path = self.root / "test_example.py"
        path.write_text(path.read_text().replace("2 + 2, 4", "2 + 2, 5"), encoding="utf-8")
        self.candidate()
        self.move("verify")
        self.assertEqual(self.state["phase"], "repair")
        self.move("repair", "Correct the isolated synthetic expectation.")
        path.write_text(path.read_text().replace("2 + 2, 5", "2 + 2, 4"), encoding="utf-8")
        self.move("candidate")
        self.move("verify")
        self.assertEqual((self.state["phase"], self.state["repairs"]), ("review", 1))
        self.assertFalse(self.state["verifications"][0]["passed"])

    def test_zero_discovered_tests_is_failure(self):
        (self.root / "test_example.py").write_text("# No tests\n", encoding="utf-8")
        self.candidate()
        self.move("verify")
        self.assertEqual(self.state["phase"], "repair")
        self.assertEqual(self.state["verifications"][-1]["checks"][0]["tests"], 0)

    def test_repair_allowance_is_not_reset_by_new_candidates(self):
        self.candidate()
        for number in range(2):
            self.move("invalidate", f"New hypothesis {number}")
            self.move("repair", f"Change method {number}")
            self.move("candidate")
        self.move("invalidate", "Still unresolved")
        self.assertEqual((self.state["phase"], self.state["repairs"]), ("blocked", 2))
        with self.assertRaises(dev.ContractError):
            self.move("repair", "Not allowed")

    def test_restart_uses_existing_count_and_init_cannot_reset(self):
        self.candidate()
        self.move("invalidate", "Input changed")
        self.move("repair", "Adjust implementation")
        reloaded = dev.read_json(self.folder / "dev-state.json")
        self.assertEqual(reloaded["repairs"], 1)
        with self.assertRaises(dev.ContractError):
            dev.initialize(self.root, self.folder, self.spec)

    def test_cannot_skip_implementation_or_review(self):
        with self.assertRaises(dev.ContractError):
            self.move("verify")
        self.passed()
        with self.assertRaises(dev.ContractError):
            self.move("document")
        with self.assertRaises(dev.ContractError):
            self.move("review")

    def test_self_review_and_wrong_candidate_are_rejected(self):
        self.passed()
        for reviewer, candidate in [("writer", None), ("independent", "wrong")]:
            self.review_record(reviewer=reviewer, candidate=candidate)
            with self.assertRaises(dev.ContractError):
                self.move("review")

    def test_review_rejection_uses_same_repair_allowance(self):
        self.passed()
        self.review_record(verdict="fail")
        self.move("review")
        self.move("repair", "Address the review defect")
        self.assertEqual(self.state["repairs"], 1)

    def test_source_change_before_verification_rejected(self):
        self.candidate()
        (self.root / "test_example.py").write_text("# changed", encoding="utf-8")
        with self.assertRaises(dev.ContractError):
            self.move("verify")

    def test_source_change_after_verification_rejected(self):
        self.passed()
        (self.root / "test_example.py").write_text("# changed", encoding="utf-8")
        self.review_record()
        with self.assertRaises(dev.ContractError):
            self.move("review")

    def test_log_change_after_verification_rejected(self):
        self.passed()
        receipt = self.state["verifications"][-1]["checks"][0]
        (self.folder / receipt["log"]).write_text("replaced", encoding="utf-8")
        self.review_record()
        with self.assertRaises(dev.ContractError):
            self.move("review")

    def test_review_evidence_change_blocks_documentation(self):
        self.passed()
        self.review_record()
        self.move("review")
        (self.folder / "review.md").write_text("changed", encoding="utf-8")
        with self.assertRaises(dev.ContractError):
            self.move("document")

    def test_empty_handoff_is_rejected(self):
        (self.folder / "plan.md").write_text("  ", encoding="utf-8")
        with self.assertRaises(dev.ContractError):
            self.move("plan")

    def test_scope_and_check_commands_are_fixed(self):
        for value in ["../secret", ".env", "workspace/chatgpt-auth/token", ".git/config"]:
            with self.assertRaises(dev.ContractError):
                dev.relative_file(self.root, value, exists=False)
        other = self.root / "workspace" / "other"
        other.mkdir()
        invalid = {**self.spec, "checks": [{"id": "EXEC", "test_file": "arbitrary.py"}]}
        with self.assertRaises(dev.ContractError):
            dev.initialize(self.root, other, invalid)

    def test_competing_writer_is_rejected_and_lock_is_cleaned(self):
        with dev.exclusive(self.folder):
            with self.assertRaises(dev.ContractError):
                with dev.exclusive(self.folder):
                    self.fail("Must not acquire the second lock")
        self.assertFalse((self.folder / ".dev-harness.lock").exists())

    def test_check_timeout_and_permission_failure_are_recorded_without_retry(self):
        self.candidate()
        for error in [subprocess.TimeoutExpired("python", 120), PermissionError("denied")]:
            with patch.object(dev.subprocess, "run", side_effect=error) as runner:
                dev.verify(self.root, self.folder, self.state)
                runner.assert_called_once()
            self.assertEqual(self.state["phase"], "repair")
            self.state["revision"] += 1  # Give each simulated failure a distinct immutable log name.


if __name__ == "__main__":
    unittest.main()
