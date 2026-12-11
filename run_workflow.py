"""CLI trigger: python run_workflow.py events/01_normal.json [--approval approve]"""
import argparse
import json

from onboarding.approval import ApprovalGate
from onboarding.workflow import OnboardingWorkflow


def main():
    p = argparse.ArgumentParser(description="Run the client onboarding workflow on JSON event files.")
    p.add_argument("events", nargs="+", help="path(s) to JSON event files")
    p.add_argument("--approval", choices=["interactive", "approve", "reject"], default="interactive")
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--base-delay", type=float, default=0.5, help="retry back-off base (seconds)")
    args = p.parse_args()

    wf = OnboardingWorkflow(".", ApprovalGate(args.approval), args.max_attempts, args.base_delay)
    for path in args.events:
        with open(path, encoding="utf-8") as fh:
            event = json.load(fh)
        print(f"\n=== {path} ===")
        result = wf.run(event)
        print(f"RESULT: {result['status']}")


if __name__ == "__main__":
    main()
