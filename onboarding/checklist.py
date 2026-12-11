"""Step 4 - transformation + decision: approved enquiry -> onboarding checklist."""
from datetime import date, timedelta

# (task, owner, due_in_days)
BASE = [
    ("Send welcome e-mail", "Account Manager", 0),
    ("Create client record in CRM", "Operations", 1),
    ("Collect signed service agreement", "Legal", 3),
    ("Collect KYC / identity documents", "Compliance", 3),
    ("Schedule kick-off call", "Account Manager", 5),
]
EXTRA = {
    "basic": [],
    "standard": [("Set up shared client workspace", "Operations", 2),
                 ("Assign named account manager", "Operations", 2)],
    "premium": [("Set up shared client workspace", "Operations", 2),
                ("Assign dedicated delivery lead", "Operations", 1),
                ("Schedule security & compliance review", "Compliance", 7)],
}


def build_checklist(event, today=None):
    """Decision rule: service_tier selects which template items are added."""
    today = today or date.today()
    tier = event["service_tier"]
    items = []
    for i, (task, owner, days) in enumerate(BASE + EXTRA[tier], start=1):
        items.append({
            "id": f"{event['enquiry_id']}-{i:02d}",
            "task": task,
            "owner": owner,
            "due": (today + timedelta(days=days)).isoformat(),
            "status": "pending",
        })
    return {
        "enquiry_id": event["enquiry_id"],
        "client": event["client"]["company"],
        "service_tier": tier,
        "generated_on": today.isoformat(),
        "items": items,
    }
