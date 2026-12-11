# Client Onboarding Workflow: AI Automations (AUTO-016)

A standalone prototype that turns an **approved client enquiry** into a **mock onboarding checklist**.
It has an explicit trigger, validation, a decision step, a logged output, mock connectors, bounded
retries and a human approval gate. **No real company system is contacted.**

Built in **Python 3.9+ (standard library only)**. The brief allows Python instead of n8n as long as the
decision logic and output are preserved.

## Quick start

```bash
python -m unittest discover -s tests -v     # 11 tests
python run_demo.py                          # runs all 7 scenarios, prints a PASS/FAIL summary
python run_workflow.py events/01_normal.json            # asks for approval in the terminal
python run_workflow.py events/01_normal.json --approval approve   # simulated reviewer
```

Outputs appear in `output/` (checklists, rejected, dead_letter, mock_outbox.jsonl), `logs/workflow.jsonl`
and `state/processed.json`. Sample runs are saved in `docs/`.

## Workflow

```mermaid
flowchart TD
  A[1 Trigger: JSON event file] --> B{2 Schema valid?}
  B -- no --> R[output/rejected/]
  B -- yes --> C{Status = approved?}
  C -- no --> R
  C -- yes --> D{3 Already onboarded?}
  D -- yes --> S[Skip duplicate and log]
  D -- no --> E[4 Decide: tier -> checklist]
  E --> F{5 Human approval}
  F -- reject --> R
  F -- approve --> G[6 Mock CRM, e-mail, tasks with bounded retries]
  G -- failed --> DL[output/dead_letter/]
  G -- ok --> O[7 Write checklist, mark done, log]
```

| Stage | Module | What it does |
|---|---|---|
| Trigger | `run_workflow.py` | Reads a JSON event file (the allowed "file/manual trigger" variant of a webhook) |
| Validation | `onboarding/validation.py` | Required fields, e-mail format, tier in `basic/standard/premium`, status must be `approved` |
| Idempotency | `onboarding/store.py` | `enquiry_id` already completed means skip |
| Decision + transform | `onboarding/checklist.py` | Tier selects the checklist: basic 5 items, standard 7, premium 8, each with owner and due date |
| Approval | `onboarding/approval.py` | Reviewer must approve before any connector is called |
| Actions | `onboarding/connectors.py` | Mock CRM, e-mail and task board, with `call_with_retries` |
| Logging | `onboarding/logger.py` | JSON-lines log, secrets and e-mail names redacted |
| Orchestration | `onboarding/workflow.py` | Wires the steps and routes every outcome |

## Event schema

```json
{
  "event_id": "evt-1001", "enquiry_id": "ENQ-2026-001", "status": "approved",
  "client": {"name": "Asha Verma", "email": "asha.verma@example.test", "company": "Verma Textiles"},
  "service_tier": "standard", "received_at": "2026-12-10T09:30:00+05:30"
}
```
An optional `"simulate": {"connector": "crm|email|tasks", "mode": "transient|permanent", "times": N}`
block injects failures into the mock connectors. It exists for testing only.

## Test events (Day 1)

| File | Purpose | Expected status |
|---|---|---|
| `01_normal.json` | Valid, approved, standard tier | `completed` |
| `02_invalid.json` | Bad e-mail, empty company, unknown tier | `rejected_invalid` |
| `03_not_approved.json` | Valid but status is `pending_review` | `rejected_not_approved` |
| `04_transient_failure_recovers.json` | CRM fails twice, then works | `completed` (2 retries logged) |
| `05_failure_retries_exhausted.json` | E-mail always times out | `failed` (3 attempts, dead-letter) |
| `06_for_human_rejection.json` | Run with `--approval reject` | `rejected_by_human` |
| `01_normal.json` replayed | Repeated event | `duplicate_skipped` |

## Acceptance checks and where they are proven

| Requirement | Behaviour | Test |
|---|---|---|
| Normal event produces the result | 7-item checklist JSON written, 3 mock calls | `test_normal_event_creates_checklist` |
| Invalid event rejected or routed safely | Errors listed, saved to `rejected/`, zero actions | `test_invalid_event_rejected_without_actions` |
| Simulated failure is logged | Each retry is a `WARN`, final failure an `ERROR`, event goes to `dead_letter/` | `test_retries_are_bounded_and_failure_logged` |
| No real external action | `socket.connect` is patched to raise during a full run; outbox entries are all `mock: true`; human rejection blocks all calls | `test_no_network_access_during_run`, `test_human_rejection_blocks_all_actions` |
| Repeated events handled as documented | Second run is skipped, outbox unchanged | `test_duplicate_event_is_skipped` |

## Design decisions

- **Decision rule.** Only `service_tier` changes the checklist. Five core items always apply. Standard adds a shared workspace and a named account manager. Premium adds a shared workspace, a dedicated delivery lead and a security and compliance review.
- **Human approval.** Approval comes after the checklist is built and before any connector call. `interactive` mode prompts in the terminal; `approve` / `reject` simulate a reviewer for demos and tests. In n8n this is a Wait / approval node.
- **Bounded retries.** At most 3 attempts per call, exponential back-off (0.5 s, 1 s). Only `TransientError` is retried. `PermanentError` fails immediately.
- **Repeated events (documented behaviour).** The idempotency key is `enquiry_id`. If it already completed, the event is skipped, logged as `WARN` and triggers no calls. Failed and rejected events are *not* marked complete, so they can be replayed after a fix.
- **Safe routing.** Nothing is silently dropped: invalid, unapproved and human-rejected events go to `output/rejected/`; failures go to `output/dead_letter/`.
- **Secrets and PII.** The logger masks any key named like `api_key`, `token`, `secret`, `password` or `authorization`, plus `sk-...` and `Bearer ...` values. E-mail names are shortened (`a***@example.test`). The same redaction applies to files written to `rejected/` and `dead_letter/`. The only credential in the project is a fake one in `.env.example`.

## Known limitations

- **Partial failure.** If the CRM call succeeds and the e-mail call then fails, a replay would call the CRM again. A production version needs per-connector idempotency keys or compensating actions.
- The idempotency store is a local JSON file and is not safe for concurrent runs. Use a database table in production.
- The approval prompt is a terminal stand-in for a real approver (Slack, e-mail link or n8n Wait node).

## Three-day plan, as delivered

1. **Day 1:** mapped trigger, schema, nodes and expected output (diagram above) and wrote the synthetic events in `events/`.
2. **Day 2:** implemented the workflow and error branch; ran normal and invalid events against the mock services.
3. **Day 3:** ran failure/recovery tests, inspected logs (`docs/sample_workflow.jsonl`), confirmed secrets are redacted and exported the project with these notes.
