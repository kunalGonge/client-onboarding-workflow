import json
import socket
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from onboarding.approval import ApprovalGate
from onboarding.workflow import OnboardingWorkflow

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    return json.loads((ROOT / "events" / name).read_text())


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def wf(self, mode="approve"):
        return OnboardingWorkflow(self.base, ApprovalGate(mode), max_attempts=3, base_delay=0,
                                  today=date(2026, 12, 10), echo=False)

    def outbox(self):
        p = self.base / "output" / "mock_outbox.jsonl"
        return p.read_text().splitlines() if p.exists() else []

    def log_text(self):
        return (self.base / "logs" / "workflow.jsonl").read_text()

    # --- acceptance check 1: normal event produces the specified result
    def test_normal_event_creates_checklist(self):
        r = self.wf().run(load("01_normal.json"))
        self.assertEqual(r["status"], "completed")
        checklist = json.loads(Path(r["checklist_path"]).read_text())
        self.assertEqual(len(checklist["items"]), 7)  # 5 base + 2 standard extras
        self.assertTrue(all(i["status"] == "pending" for i in checklist["items"]))
        self.assertEqual(len(self.outbox()), 3)

    def test_tier_changes_checklist_size(self):
        event = load("01_normal.json")
        event["service_tier"], event["enquiry_id"] = "premium", "ENQ-P"
        r = self.wf().run(event)
        self.assertEqual(len(json.loads(Path(r["checklist_path"]).read_text())["items"]), 8)

    # --- acceptance check 2: invalid event rejected / routed safely
    def test_invalid_event_rejected_without_actions(self):
        r = self.wf().run(load("02_invalid.json"))
        self.assertEqual(r["status"], "rejected_invalid")
        self.assertGreaterEqual(len(r["errors"]), 3)
        self.assertEqual(self.outbox(), [])
        self.assertTrue(Path(r["routed_to"]).exists())

    def test_not_approved_enquiry_routed_safely(self):
        r = self.wf().run(load("03_not_approved.json"))
        self.assertEqual(r["status"], "rejected_not_approved")
        self.assertEqual(self.outbox(), [])

    # --- acceptance check 3: simulated failure is logged
    def test_transient_failure_retries_then_recovers(self):
        r = self.wf().run(load("04_transient_failure_recovers.json"))
        self.assertEqual(r["status"], "completed")
        self.assertEqual(self.log_text().count('"step": "retry"'), 2)

    def test_retries_are_bounded_and_failure_logged(self):
        r = self.wf().run(load("05_failure_retries_exhausted.json"))
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self.log_text().count('"step": "retry"'), 3)  # exactly max_attempts
        self.assertIn('"level": "ERROR"', self.log_text())
        self.assertTrue(Path(r["routed_to"]).parent.name == "dead_letter")
        # failed events are NOT marked done, so they can be replayed later
        self.assertFalse(self.wf().store.is_done("ENQ-2026-005"))

    def test_permanent_failure_is_not_retried(self):
        event = load("01_normal.json")
        event["enquiry_id"] = "ENQ-PERM"
        event["simulate"] = {"connector": "crm", "mode": "permanent"}
        r = self.wf().run(event)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self.log_text().count('"step": "retry"'), 0)

    # --- acceptance check 4: no real external action
    def test_human_rejection_blocks_all_actions(self):
        r = self.wf("reject").run(load("06_for_human_rejection.json"))
        self.assertEqual(r["status"], "rejected_by_human")
        self.assertEqual(self.outbox(), [])

    def test_no_network_access_during_run(self):
        with mock.patch.object(socket.socket, "connect", side_effect=AssertionError("network used!")):
            r = self.wf().run(load("01_normal.json"))
        self.assertEqual(r["status"], "completed")
        self.assertTrue(all(json.loads(l)["mock"] is True for l in self.outbox()))

    # --- acceptance check 5: repeated events handled as documented
    def test_duplicate_event_is_skipped(self):
        wf = self.wf()
        wf.run(load("01_normal.json"))
        calls_before = len(self.outbox())
        r = wf.run(load("01_normal.json"))
        self.assertEqual(r["status"], "duplicate_skipped")
        self.assertEqual(len(self.outbox()), calls_before)

    # --- security: secrets and PII redacted in logs
    def test_logs_are_redacted(self):
        self.wf().run(load("01_normal.json"))
        text = self.log_text()
        self.assertNotIn("asha.verma@example.test", text)
        self.assertIn("a***@example.test", text)
        self.assertNotIn("sk-mock-1234567890abcdef", text)


if __name__ == "__main__":
    unittest.main()
