"""Step 2 - validation. Returns a list of human-readable errors (empty = valid)."""
import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIERS = {"basic", "standard", "premium"}
REQUIRED_TOP = ("event_id", "enquiry_id", "status", "client", "service_tier")
REQUIRED_CLIENT = ("name", "email", "company")


def validate_event(event):
    errors = []
    if not isinstance(event, dict):
        return ["event must be a JSON object"]
    for key in REQUIRED_TOP:
        if not event.get(key):
            errors.append(f"missing required field: {key}")
    client = event.get("client")
    if isinstance(client, dict):
        for key in REQUIRED_CLIENT:
            if not str(client.get(key, "")).strip():
                errors.append(f"missing required field: client.{key}")
        email = str(client.get("email", ""))
        if email and not EMAIL_RE.match(email):
            errors.append("client.email is not a valid e-mail address")
    elif client is not None:
        errors.append("client must be an object")
    tier = event.get("service_tier")
    if tier and tier not in TIERS:
        errors.append(f"service_tier must be one of {sorted(TIERS)}, got '{tier}'")
    return errors


def is_approved(event):
    """Business gate: only approved enquiries may be onboarded."""
    return str(event.get("status", "")).lower() == "approved"
