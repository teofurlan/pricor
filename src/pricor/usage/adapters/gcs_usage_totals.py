"""`UsageTotals` in one Cloud Storage object shared by every instance.

A write is accepted only if the object is still the one that was read, so two instances
counting at once retry instead of overwriting each other.
"""

import json
from typing import Any

from pricor.usage.ports.usage_totals import DailyTotals, count

BLOB_NAME = "usage/daily.json"
_ATTEMPTS = 5
_TIMEOUT_SECONDS = 5.0


class GcsUsageTotals:
    def __init__(self, bucket_name: str, client: Any | None = None) -> None:
        self._bucket_name = bucket_name
        self._client = client

    def _bucket(self) -> Any:
        if self._client is None:
            from google.cloud import storage  # lazy import

            self._client = storage.Client()
        return self._client.bucket(self._bucket_name)

    def add(self, day: str, event: str) -> None:
        from google.api_core.exceptions import PreconditionFailed  # lazy import

        bucket = self._bucket()
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                totals, generation = self._load(bucket)
                bucket.blob(BLOB_NAME).upload_from_string(
                    json.dumps(count(totals, day, event)),
                    content_type="application/json",
                    if_generation_match=generation,
                    timeout=_TIMEOUT_SECONDS,
                )
                return
            except PreconditionFailed:
                if attempt == _ATTEMPTS:
                    raise

    def read(self) -> DailyTotals:
        return self._load(self._bucket())[0]

    def _load(self, bucket: Any) -> tuple[DailyTotals, int]:
        """The totals and the generation they were read at (0: no object yet)."""
        blob = bucket.get_blob(BLOB_NAME, timeout=_TIMEOUT_SECONDS)
        if blob is None:
            return {}, 0
        data = blob.download_as_bytes(if_generation_match=blob.generation, timeout=_TIMEOUT_SECONDS)
        return json.loads(data), blob.generation
