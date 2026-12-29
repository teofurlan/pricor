"""Service endpoints: `/activity`, `/samples`, `/events`, `/warm-up`, `/config`."""

import asyncio
import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Body
from fastapi.responses import Response

from pricor.importing.adapters.pdf_price_list_reader import MAX_VISION_PAGES
from pricor.importing.adapters.spreadsheet_reader import MAX_ROWS
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.errors import _error
from pricor.entrypoints.http.report_presenters import activity_body
from pricor.entrypoints.http.uploads import ALLOWED_EXTENSIONS
from pricor.samples import SAMPLES, XLSX_CONTENT_TYPE, find_sample

logger = logging.getLogger(__name__)
events_logger = logging.getLogger("pricor.events")
EVENT_NAMES = frozenset(
    {
        "landing_visit",
        "visit",
        "import_started",
        "approved",
        "downloaded",
        "signs_visit",
        "signs_list_loaded",
        "signs_printed",
    }
)
_GROUP = re.compile(r"[a-z0-9_-]{1,40}")


class _WarmUp:
    """Runs the warm-up at most once, in a daemon thread, whoever asks first (startup or a visit)."""

    def __init__(self, warm_up: Callable[[], None]):
        self._warm_up = warm_up
        self._lock = threading.Lock()
        self._started = False
        self._done = threading.Event()
        self._ok = False

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(target=self._run, name="model-warm-up", daemon=True).start()

    def _run(self) -> None:
        try:
            self._warm_up()
            self._ok = True
        except Exception as error:  # a failed warm-up only costs the first import its load time
            logger.warning("model warm-up failed (%s: %s); models load on first use", type(error).__name__, error)
        finally:
            self._done.set()

    def wait(self, timeout: float) -> str:
        self.start()
        if not self._done.wait(timeout):
            return "loading"
        return "ready" if self._ok else "unavailable"

    async def wait_async(self, timeout: float, poll: float = 0.25) -> str:
        """Like `wait`, but awaits on the event loop, so a waiting request holds no worker thread."""
        self.start()
        deadline = time.monotonic() + timeout
        while not self._done.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "loading"
            await asyncio.sleep(min(poll, remaining))
        return "ready" if self._ok else "unavailable"


def build_router(dependencies: ApiDependencies, warm_up: _WarmUp | None) -> APIRouter:
    router = APIRouter()

    @router.get("/activity")
    def recent_activity() -> dict[str, Any]:
        if dependencies.activity is None:
            raise InvalidOperationError("the price history is not available")
        return activity_body(dependencies.activity.summary())

    @router.get("/samples")
    def list_samples() -> list[dict[str, Any]]:
        return [
            {
                "id": sample.id,
                "file_name": sample.file_name,
                "supplier_name": sample.supplier_name,
                "week": sample.week,
                "title": sample.title,
                "description": sample.description,
            }
            for sample in SAMPLES
        ]

    @router.get("/samples/{sample_id}")
    def get_sample_file(sample_id: str) -> Response:
        sample = find_sample(sample_id)
        if sample is None or not sample.path.is_file():
            return _error(404, "sample_not_found", f"no sample list {sample_id!r}")
        return Response(
            sample.path.read_bytes(),
            media_type=XLSX_CONTENT_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{sample.file_name}"'},
        )

    @router.post("/events", status_code=204)
    def record_event(body: Annotated[dict[str, Any], Body()]) -> Response:
        event = body.get("event")
        if not isinstance(event, str) or event not in EVENT_NAMES:
            raise InvalidInputError(f"unknown event; use one of: {', '.join(sorted(EVENT_NAMES))}")
        group = body.get("group")
        kept = group if isinstance(group, str) and _GROUP.fullmatch(group) else "-"
        events_logger.info("pricor_event event=%s group=%s", event, kept)
        if dependencies.record_usage is not None:
            dependencies.record_usage(event)
        return Response(status_code=204)

    @router.post("/warm-up")
    async def warm_up_models() -> dict[str, str]:
        # Async handler: the wait sleeps on the event loop instead of holding a threadpool worker,
        # so concurrent visits during a cold start do not starve other requests. The open request
        # is what keeps Cloud Run's CPU allocated while the model loads.
        if warm_up is None:
            return {"models": "unavailable"}
        return {"models": await warm_up.wait_async(dependencies.warm_up_timeout)}

    @router.get("/config")
    def get_config() -> dict[str, Any]:
        body: dict[str, Any] = {
            "model_provider": dependencies.model_provider,
            "demo": dependencies.demo,
            "workspaces": dependencies.workspaces,
            # What the supported-files page shows; spreadsheets and PDFs share the row limit.
            "upload_limits": {
                "extensions": sorted(ALLOWED_EXTENSIONS),
                "max_upload_bytes": dependencies.max_upload_bytes,
                "max_rows": MAX_ROWS,
                "max_vision_pages": MAX_VISION_PAGES,
            },
        }
        if dependencies.google_client_id:
            body["google_client_id"] = dependencies.google_client_id
        return body

    return router
