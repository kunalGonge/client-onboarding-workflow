"""Mock connectors + bounded retry helper.

Nothing here touches the network. Every "external action" is appended to
output/mock_outbox.jsonl so you can see what WOULD have been sent.
Failures can be injected per connector for the failure/recovery test.
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path


class TransientError(Exception):
    """Temporary fault (timeout, 503). Safe to retry."""


class PermanentError(Exception):
    """Non-retryable fault (400, auth). Fail fast."""


class RetriesExhausted(Exception):
    """Transient errors persisted past the retry bound."""


class MockConnector:
    name = "mock"

    def __init__(self, outbox_path, fail_mode=None, fail_times=0):
        self.outbox_path = Path(outbox_path)
        self.outbox_path.parent.mkdir(parents=True, exist_ok=True)
        self.fail_mode = fail_mode      # None | "transient" | "permanent"
        self.fail_times = fail_times    # transient: fail this many calls, then succeed
        self.calls = 0
        # Fake credential, only here to prove the logger redacts secrets.
        self.api_key = os.environ.get("MOCK_API_KEY", "sk-mock-1234567890abcdef")

    def _call(self, action, payload):
        self.calls += 1
        if self.fail_mode == "permanent":
            raise PermanentError(f"{self.name}: simulated permanent failure (HTTP 400)")
        if self.fail_mode == "transient" and self.calls <= self.fail_times:
            raise TransientError(f"{self.name}: simulated timeout (HTTP 503), call #{self.calls}")
        entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "connector": self.name, "action": action, "mock": True, "payload": payload}
        with self.outbox_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return {"ok": True, "mock": True, "action": action}


class MockCRM(MockConnector):
    name = "crm"

    def create_client(self, event):
        return self._call("create_client_record",
                          {"enquiry_id": event["enquiry_id"], "company": event["client"]["company"]})


class MockEmail(MockConnector):
    name = "email"

    def send_welcome(self, event):
        return self._call("send_welcome_email",
                          {"to": event["client"]["email"], "template": "welcome_v1"})


class MockTaskBoard(MockConnector):
    name = "tasks"

    def create_tasks(self, checklist):
        return self._call("create_tasks",
                          {"enquiry_id": checklist["enquiry_id"], "count": len(checklist["items"])})


def build_connectors(outbox_path, simulate=None):
    """simulate (test-only): {"connector": "crm|email|tasks", "mode": "transient|permanent", "times": N}"""
    conns = {"crm": MockCRM(outbox_path), "email": MockEmail(outbox_path),
             "tasks": MockTaskBoard(outbox_path)}
    if simulate:
        target = conns[simulate["connector"]]
        target.fail_mode = simulate["mode"]
        target.fail_times = int(simulate.get("times", 1))
    return conns


def call_with_retries(fn, label, logger, max_attempts=3, base_delay=0.5):
    """Bounded retries with exponential back-off. Only TransientError is retried."""
    for attempt in range(1, max_attempts + 1):
        try:
            result = fn()
            logger.log("connector", f"{label} succeeded", attempt=attempt)
            return result
        except TransientError as exc:
            logger.log("retry", f"{label} failed (attempt {attempt}/{max_attempts}): {exc}",
                       level="WARN", attempt=attempt)
            if attempt == max_attempts:
                raise RetriesExhausted(f"{label}: gave up after {max_attempts} attempts") from exc
            time.sleep(base_delay * 2 ** (attempt - 1))
