"""Step 5 - human approval gate. No external action runs before this returns True."""


class ApprovalGate:
    """mode: 'interactive' (asks on the terminal), 'approve' / 'reject' (simulated reviewer,
    used for demos and tests). In n8n this would be a Wait/Approval node."""

    def __init__(self, mode="interactive", input_fn=input):
        if mode not in ("interactive", "approve", "reject"):
            raise ValueError("mode must be interactive, approve or reject")
        self.mode, self.input_fn = mode, input_fn

    def request(self, event, checklist, planned_actions):
        if self.mode == "approve":
            return True, "simulated-reviewer", "auto-approved for demo/test"
        if self.mode == "reject":
            return False, "simulated-reviewer", "auto-rejected for demo/test"
        print(f"\nApproval needed for {event['enquiry_id']} ({checklist['client']}, "
              f"{checklist['service_tier']}): {len(checklist['items'])} checklist items")
        for action in planned_actions:
            print(f"  - will call mock connector: {action}")
        answer = self.input_fn("Approve these external actions? [y/N] ").strip().lower()
        return answer in ("y", "yes"), "human-reviewer", "interactive decision"
