"""Orchestrator: trigger -> validate -> idempotency -> decide -> approve -> act -> log."""
import json
import uuid
from datetime import date
from pathlib import Path

from .approval import ApprovalGate
from .checklist import build_checklist
from .connectors import (PermanentError, RetriesExhausted, build_connectors,
                         call_with_retries)
from .logger import WorkflowLogger, redact
from .store import ProcessedStore
from .validation import is_approved, validate_event


class OnboardingWorkflow:
    def __init__(self, base_dir=".", approval=None, max_attempts=3, base_delay=0.5,
                 today=None, echo=True):
        self.base = Path(base_dir)
        self.out = self.base / "output"
        self.log = WorkflowLogger(self.base / "logs" / "workflow.jsonl", echo=echo)
        self.store = ProcessedStore(self.base / "state" / "processed.json")
        self.approval = approval or ApprovalGate("interactive")
        self.max_attempts, self.base_delay = max_attempts, base_delay
        self.today = today or date.today()

    # ---- helpers -------------------------------------------------------
    def _write(self, folder, name, payload):
        path = self.out / folder / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(redact(payload), indent=2))
        return str(path)

    def _result(self, status, run_id, event_id, **extra):
        return {"status": status, "run_id": run_id, "event_id": event_id, **extra}

    # ---- main entry ----------------------------------------------------
    def run(self, event):
        run_id = uuid.uuid4().hex[:8]
        event_id = event.get("event_id", "unknown") if isinstance(event, dict) else "unknown"
        self.log.bind(run_id, event_id)

        # 1. TRIGGER
        self.log.log("trigger", "event received", payload=event)

        # 2. VALIDATION
        errors = validate_event(event)
        if errors:
            path = self._write("rejected", f"{event_id}", {"reason": "invalid", "errors": errors, "event": event})
            self.log.log("validate", "event rejected: invalid schema", level="WARN", errors=errors)
            return self._result("rejected_invalid", run_id, event_id, errors=errors, routed_to=path)
        self.log.log("validate", "schema valid")

        if not is_approved(event):
            path = self._write("rejected", f"{event_id}", {"reason": "not_approved", "event": event})
            self.log.log("validate", f"enquiry status is '{event['status']}', not approved: routed to rejected/",
                         level="WARN")
            return self._result("rejected_not_approved", run_id, event_id, routed_to=path)

        # 3. IDEMPOTENCY (repeated events)
        key = event["enquiry_id"]
        if self.store.is_done(key):
            self.log.log("dedupe", f"{key} already onboarded: duplicate skipped, no actions taken", level="WARN")
            return self._result("duplicate_skipped", run_id, event_id, enquiry_id=key)

        # 4. TRANSFORM + DECISION
        checklist = build_checklist(event, self.today)
        self.log.log("decide", f"tier '{checklist['service_tier']}' -> {len(checklist['items'])} checklist items")

        # 5. HUMAN APPROVAL before any external action
        planned = ["crm.create_client", "email.send_welcome", "tasks.create_tasks"]
        ok, reviewer, reason = self.approval.request(event, checklist, planned)
        self.log.log("approval", f"{'APPROVED' if ok else 'REJECTED'} by {reviewer}: {reason}",
                     level="INFO" if ok else "WARN")
        if not ok:
            path = self._write("rejected", f"{event_id}", {"reason": "human_rejected", "checklist": checklist})
            return self._result("rejected_by_human", run_id, event_id, routed_to=path)

        # 6. EXTERNAL ACTIONS (mock connectors, bounded retries)
        conns = build_connectors(self.out / "mock_outbox.jsonl", event.get("simulate"))
        self.log.log("connector", "mock connectors initialised (no real systems)",
                     config={n: {"mock": True, "api_key": c.api_key} for n, c in conns.items()})
        steps = [("crm.create_client", lambda: conns["crm"].create_client(event)),
                 ("email.send_welcome", lambda: conns["email"].send_welcome(event)),
                 ("tasks.create_tasks", lambda: conns["tasks"].create_tasks(checklist))]
        try:
            for label, fn in steps:
                call_with_retries(fn, label, self.log, self.max_attempts, self.base_delay)
        except (RetriesExhausted, PermanentError) as exc:
            path = self._write("dead_letter", f"{event_id}", {"error": str(exc), "event": event})
            self.log.log("failure", f"workflow failed: {exc}. Event sent to dead_letter/ for manual replay",
                         level="ERROR")
            return self._result("failed", run_id, event_id, error=str(exc), routed_to=path)

        # 7. LOGGED OUTPUT
        path = self._write("checklists", key, checklist)
        self.store.mark_done(key, {"event_id": event_id, "run_id": run_id})
        self.log.log("output", f"checklist written to {path}; enquiry marked as onboarded")
        return self._result("completed", run_id, event_id, enquiry_id=key, checklist_path=path)
