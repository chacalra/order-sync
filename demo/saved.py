"""Keeps the demo's data in a file, so it is still there after a restart."""

import json
import os
from pathlib import Path


class Saved:
    def __init__(self, name, start):
        self.path = Path(os.environ.get("DEMO_FOLDER", "data/demo")) / name
        self.data = json.loads(self.path.read_text()) if self.path.exists() else start

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data))
