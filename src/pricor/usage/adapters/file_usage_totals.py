"""`UsageTotals` in a local JSON file, for a server without a bucket."""

import json
import os
from pathlib import Path
import threading

from pricor.usage.ports.usage_totals import DailyTotals, count


class FileUsageTotals:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()

    def add(self, day: str, event: str) -> None:
        with self._lock:
            totals = count(self.read(), day, event)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            staged = self._path.with_suffix(".tmp")
            staged.write_text(json.dumps(totals), encoding="utf-8")
            os.replace(staged, self._path)

    def read(self) -> DailyTotals:
        if not self._path.is_file():
            return {}
        return json.loads(self._path.read_text(encoding="utf-8"))
