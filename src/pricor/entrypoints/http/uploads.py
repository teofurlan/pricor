"""Upload limits and the safe, size-checked storage of an uploaded file."""

import re
from pathlib import Path

from fastapi import UploadFile

from pricor.shared.ports.spreadsheet import FileTooLargeError, UnsupportedFormatError

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_EXTENSIONS = frozenset({".csv", ".xlsx", ".xlsm", ".xls", ".pdf"})
TEMPLATE_EXTENSIONS = ALLOWED_EXTENSIONS
_CHUNK = 1024 * 1024
# Letters in any script, digits, spaces, dots and dashes survive; separators and the
# characters Windows forbids in file names do not.
_UNSAFE = re.compile(r"[^\w .-]+")


def _safe_name(filename: str | None) -> str:
    base = (filename or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE.sub("_", base).strip("._ ") or "upload"
    return name[:100]


def _store_upload(
    upload: UploadFile, directory: Path, limit: int, allowed: frozenset[str] = ALLOWED_EXTENSIONS
) -> Path:
    name = _safe_name(upload.filename)
    if Path(name).suffix.lower() not in allowed:
        raise UnsupportedFormatError(
            f"unsupported file type; use one of: {', '.join(sorted(allowed))}"
        )
    target = directory / name
    written = 0
    with target.open("wb") as handle:
        while chunk := upload.file.read(_CHUNK):
            written += len(chunk)
            if written > limit:
                raise FileTooLargeError(f"the file is larger than {limit // (1024 * 1024)} MB")
            handle.write(chunk)
    return target
