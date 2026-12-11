"""Runs every scenario end-to-end against the mock services and prints a summary.
Usage: python run_demo.py   (resets output/, logs/ and state/ first)"""
import json
import shutil
from pathlib import Path

from onboarding.approval import ApprovalGate
from onboarding.workflow import OnboardingWorkflow

SCENARIOS = [  # (title, event file, approval mode, expected status)
    ("1. Normal approved enquiry",            "events/01_normal.json",                    "approve", "completed"),
    ("2. Same event replayed (duplicate)",    "events/01_normal.json",                    "approve", "duplicate_skipped"),
    ("3. Invalid event",                      "events/02_invalid.json",                   "approve", "rejected_invalid"),
    ("4. Enquiry not approved",               "events/03_not_approved.json",              "approve", "rejected_not_approved"),
    ("5. Transient failure, recovers",        "events/04_transient_failure_recovers.json","approve", "completed"),
    ("6. Failure, retries exhausted",         "events/05_failure_retries_exhausted.json", "approve", "failed"),
    ("7. Human reviewer rejects",             "events/06_for_human_rejection.json",       "reject",  "rejected_by_human"),
]


def main():
    for folder in ("output", "logs", "state"):
        shutil.rmtree(folder, ignore_errors=True)
    rows = []
    for title, path, mode, expected in SCENARIOS:
        print(f"\n--- {title} ---")
        wf = OnboardingWorkflow(".", ApprovalGate(mode), max_attempts=3, base_delay=0.05)
        result = wf.run(json.loads(Path(path).read_text()))
        rows.append((title, result["status"], expected))

    outbox = Path("output/mock_outbox.jsonl")
    n_calls = len(outbox.read_text().splitlines()) if outbox.exists() else 0
    print("\n" + "=" * 70 + "\nSUMMARY")
    ok = True
    for title, got, expected in rows:
        flag = "PASS" if got == expected else "FAIL"
        ok &= got == expected
        print(f"{flag}  {title:<40} -> {got}")
    print(f"\nMock external calls recorded: {n_calls} (all mock, no network). Log: logs/workflow.jsonl")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
