"""`WorkspaceBackup` adapter that saves and restores workspace SQLite files from Google Cloud Storage."""

import base64
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
import hashlib
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any

from pricor.workspaces.ports.workspace_backup import (
    ANY_VERSION,
    BackupConflictError,
    StoredWorkspace,
    WorkspaceBackup,
)

logger = logging.getLogger(__name__)

DEFAULT_PREFIX = "workspaces/"
_RESTORE_ATTEMPTS = 3
# Only names made of a workspace key, so the account store next to them is never listed.
_WORKSPACE_FILE = re.compile(r"([0-9a-f]{64})\.sqlite")


def _validate_sqlite_file(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        row = conn.execute("PRAGMA quick_check").fetchone()
    if not row or row[0] != "ok":
        raise sqlite3.DatabaseError("restored SQLite file failed quick_check")


class GcsWorkspaceBackup(WorkspaceBackup):
    """Backs up workspaces to a Google Cloud Storage bucket so they survive instance restarts."""

    def __init__(
        self,
        bucket_name: str,
        client: Any | None = None,
        prefix: str = DEFAULT_PREFIX,
    ) -> None:
        if not bucket_name.strip():
            raise ValueError("bucket_name must not be empty")
        self._bucket_name = bucket_name.strip()
        self._prefix = prefix
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            from google.cloud import storage  # lazy import
            self._client = storage.Client()
        return self._client

    def _blob_name(self, key: str) -> str:
        return f"{self._prefix}{key}.sqlite"

    def _stored_blob(self, key: str) -> Any | None:
        """The stored object with its current metadata, or None when there is none."""
        return self._get_client().bucket(self._bucket_name).get_blob(self._blob_name(key))

    def version(self, key: str) -> int | None:
        blob = self._stored_blob(key)
        return None if blob is None else blob.generation

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        from google.api_core.exceptions import PreconditionFailed  # lazy import

        blob = self._get_client().bucket(self._bucket_name).blob(self._blob_name(key))
        if expected == ANY_VERSION:
            blob.upload_from_filename(str(source))
            return blob.generation
        try:
            # Generation 0 matches only when there is no object yet.
            blob.upload_from_filename(str(source), if_generation_match=expected or 0)
        except Exception as error:
            # The upload may have been stored although its answer was lost, and the library's own
            # retry then finds "another" version: ours.
            stored = self._stored_as(key, source)
            if stored is not None:
                return stored
            if isinstance(error, PreconditionFailed):
                raise BackupConflictError("the stored copy changed") from error
            raise
        return blob.generation

    def _stored_as(self, key: str, source: Path) -> int | None:
        """The version of the stored copy when it is exactly `source`; None if not, or unknown."""
        try:
            stored = self._stored_blob(key)
        except Exception as error:
            logger.warning("stored copy not checked after an upload (%s)", type(error).__name__)
            return None
        digest = base64.b64encode(hashlib.md5(source.read_bytes()).digest()).decode("ascii")
        return stored.generation if stored is not None and stored.md5_hash == digest else None

    def restore(self, key: str, target: Path) -> int | None:
        from google.api_core.exceptions import NotFound, PreconditionFailed  # lazy import

        for _ in range(_RESTORE_ATTEMPTS):
            blob = self._stored_blob(key)
            if blob is None:
                return None
            target.parent.mkdir(parents=True, exist_ok=True)
            # Download to a temporary file in the same directory, then rename atomically
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as tmp:
                tmp_path = Path(tmp.name)
            try:
                blob.download_to_filename(str(tmp_path), if_generation_match=blob.generation)
                _validate_sqlite_file(tmp_path)
                os.replace(tmp_path, target)
                return blob.generation
            except (NotFound, PreconditionFailed):
                tmp_path.unlink(missing_ok=True)  # replaced after its metadata was read
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        raise BackupConflictError("the stored copy kept being replaced")

    def delete(self, key: str) -> None:
        client = self._get_client()
        bucket = client.bucket(self._bucket_name)
        blob = bucket.blob(self._blob_name(key))
        if blob.exists():
            blob.delete()

    def touch(self, key: str) -> bool:
        from google.api_core.exceptions import NotFound  # lazy import

        blob = self._get_client().bucket(self._bucket_name).blob(self._blob_name(key))
        # Any metadata change moves the object's `updated` time, which `stored` reads.
        blob.metadata = {"last_used": datetime.now(UTC).isoformat()}
        try:
            blob.patch()
        except NotFound:
            return False
        return True

    def stored(self) -> Iterator[StoredWorkspace]:
        for blob in self._get_client().list_blobs(self._bucket_name, prefix=self._prefix):
            name = _WORKSPACE_FILE.fullmatch(blob.name.removeprefix(self._prefix))
            if name is not None:
                yield StoredWorkspace(name[1], blob.updated, (blob.generation, blob.metageneration))

    def delete_unchanged(self, stored: StoredWorkspace) -> bool:
        from google.api_core.exceptions import NotFound, PreconditionFailed  # lazy import

        generation, metageneration = stored.version
        blob = self._get_client().bucket(self._bucket_name).blob(self._blob_name(stored.key))
        try:
            blob.delete(if_generation_match=generation, if_metageneration_match=metageneration)
        except (NotFound, PreconditionFailed):
            return False
        return True
