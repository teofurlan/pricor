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
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_MAX_DISPLAY_NAME = 255


def _base_name(filename: str | None) -> str:
    return (filename or "").replace("\\", "/").rsplit("/", 1)[-1]


def _safe_name(filename: str | None) -> str:
    """The name used on disk."""
    name = _UNSAFE.sub("_", _base_name(filename)).strip("._ ") or "upload"
    return name[:100]


def _display_name(filename: str | None) -> str:
    """The name shown to the user: the original one, without folders or control characters.

    Never use it to build a path; `_safe_name` does that.
    """
    name = _CONTROL.sub("", _base_name(filename)).strip() or "upload"
    return name[:_MAX_DISPLAY_NAME]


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
