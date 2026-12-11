"""Idempotency store: remembers which enquiries were fully onboarded."""
import json
from pathlib import Path


class ProcessedStore:
    def __init__(self, path="state/processed.json"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}

    def is_done(self, key):
        return key in self.data

    def mark_done(self, key, info):
        self.data[key] = info
        self.path.write_text(json.dumps(self.data, indent=2))
