"""Structured JSON-lines logger with secret/PII redaction."""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REDACTED = "***REDACTED***"
SECRET_KEYS = re.compile(r"(api[_-]?key|token|secret|password|authorization|bearer)", re.I)
SECRET_VALUES = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]+)")
EMAIL = re.compile(r"([A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]*@([A-Za-z0-9.\-]+)")


def redact(value):
    """Recursively redact secret-looking keys/values and mask e-mail local parts."""
    if isinstance(value, dict):
        return {k: (REDACTED if SECRET_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        value = SECRET_VALUES.sub(REDACTED, value)
        return EMAIL.sub(r"\1***@\2", value)
    return value


class WorkflowLogger:
    def __init__(self, path="logs/workflow.jsonl", echo=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.echo = echo
        self.run_id = None
        self.event_id = None

    def bind(self, run_id, event_id):
        self.run_id, self.event_id = run_id, event_id

    def log(self, step, message, level="INFO", **data):
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": self.run_id,
            "event_id": self.event_id,
            "level": level,
            "step": step,
            "message": message,
            "data": redact(data),
        }
        record = redact(record)  # second pass: free-text messages too
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        if self.echo:
            print(f"[{record['level']:<5}] {step:<11} {record['message']}", file=sys.stdout)
        return record
