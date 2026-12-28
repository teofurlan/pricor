"""`UsageTotals` in one Cloud Storage object shared by every instance.

Inside an instance, one request at a time writes and takes along whatever the others counted
meanwhile, so a burst of visits costs few writes and a slow bucket holds a single request.
Between instances, a write is accepted only if the object is still the one that was read;
otherwise it is read again and retried.
"""

from collections import Counter
import json
import random
import threading
import time
from typing import Any

from pricor.usage.ports.usage_totals import DailyTotals, count

BLOB_NAME = "usage/daily.json"
# The longest a visitor's request may spend saving counts; what is left goes with the next event.
BUDGET_SECONDS = 5.0
_CALL_SECONDS = 3.0
_MAX_PAUSE_SECONDS = 1.0


class GcsUsageTotals:
    def __init__(self, bucket_name: str, client: Any | None = None) -> None:
        self._bucket_name = bucket_name
        self._client = client
        self._lock = threading.Lock()  # guards the two fields below, never held during a request
        self._pending: Counter[tuple[str, str]] = Counter()
        self._writing = False

    def _bucket(self) -> Any:
        if self._client is None:
            from google.cloud import storage  # lazy import

            self._client = storage.Client()
        return self._client.bucket(self._bucket_name)

    def add(self, day: str, event: str) -> None:
        with self._lock:
            self._pending[(day, event)] += 1
            if self._writing:
                return  # the request that is writing takes this one too
            self._writing = True
        batch: Counter[tuple[str, str]] = Counter()
        try:
            self._write_pending(batch)
        except BaseException:
            with self._lock:
                self._pending.update(batch)
                self._writing = False
            raise

    def _write_pending(self, batch: Counter[tuple[str, str]]) -> None:
        """Write until nothing is pending or the time is up. `batch` holds what is not saved yet."""
        from google.api_core.exceptions import PreconditionFailed, TooManyRequests  # lazy import

        deadline = time.monotonic() + BUDGET_SECONDS
        bucket = self._bucket()
        conflicts = 0
        while True:
            with self._lock:
                # Decided under the lock: an event counted from here on starts its own write.
                if not batch and (not self._pending or time.monotonic() >= deadline):
                    self._writing = False
                    return
                batch.update(self._pending)
                self._pending.clear()
            try:
                self._write(bucket, batch, deadline)
            except (PreconditionFailed, TooManyRequests):
                conflicts += 1
                pause = random.uniform(0, min(_MAX_PAUSE_SECONDS, 0.05 * 2**conflicts))
                if time.monotonic() + pause >= deadline:
                    raise
                time.sleep(pause)
            else:
                batch.clear()
                conflicts = 0

    def _write(self, bucket: Any, batch: Counter[tuple[str, str]], deadline: float) -> None:
        totals, generation = self._load(bucket, deadline)
        for (day, event), times in batch.items():
            count(totals, day, event, times)
        bucket.blob(BLOB_NAME).upload_from_string(
            json.dumps(totals),
            content_type="application/json",
            if_generation_match=generation,
            timeout=_time_left(deadline),
            retry=None,
        )

    def read(self) -> DailyTotals:
        return self._load(self._bucket(), time.monotonic() + BUDGET_SECONDS)[0]

    def _load(self, bucket: Any, deadline: float) -> tuple[DailyTotals, int]:
        """The totals and the generation they were read at (0: no object yet)."""
        # `retry=None` everywhere: by default the library retries each call for two minutes.
        blob = bucket.get_blob(BLOB_NAME, timeout=_time_left(deadline), retry=None)
        if blob is None:
            return {}, 0
        data = blob.download_as_bytes(
            if_generation_match=blob.generation, timeout=_time_left(deadline), retry=None
        )
        return json.loads(data), blob.generation


def _time_left(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("no time left to reach the usage totals")
    return min(_CALL_SECONDS, left)
