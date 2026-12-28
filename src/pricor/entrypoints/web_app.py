"""Serves the built React app next to the API.

`npm --prefix web run build` (Astro) writes the site to `src/pricor/web_dist/`: one HTML
page per route (`index.html` is the public landing, `app/index.html` the React app) plus
hashed assets. The build output is generated, not committed. When it is missing, `/` answers with a short
plain-text note on how to build it and the API keeps working.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

DEFAULT_WEB_DIST = Path(__file__).resolve().parent.parent / "web_dist"

# Paths owned by the API: an unknown one is a JSON 404, never the HTML shell.
_API_PREFIXES = frozenset({"imports", "usage", "docs", "redoc", "openapi.json"})

_NOT_BUILT = (
    "Pricor is running, but the web app has not been built yet.\n"
    "\n"
    "Build it once with:\n"
    "\n"
    "    npm --prefix web ci\n"
    "    npm --prefix web run build\n"
    "\n"
    "Then reload this page. The API is available meanwhile at /docs.\n"
)


def install_web_app(app: FastAPI, directory: Path) -> None:
    """Add the catch-all routes for the site. Call it after the API routes.

    A path is answered by, in order: the file itself; the page of that folder
    (`/app` -> `app/index.html`); the page of its first segment, so client-side routes
    inside a section keep their shell (`/app/anything` -> `app/index.html`); and finally
    the landing page.
    """
    root = directory.resolve()
    index = root / "index.html"

    @app.get("/", include_in_schema=False)
    def landing() -> Response:
        return _page(index)

    @app.get("/{path:path}", include_in_schema=False)
    def asset_or_page(path: str) -> Response:
        first = path.split("/", 1)[0]
        if first in _API_PREFIXES:
            return JSONResponse(
                {"error": {"code": "not_found", "message": "unknown path"}}, status_code=404
            )
        candidate = _inside(root, path)
        if candidate is not None and candidate.is_file():
            if candidate.suffix == ".html":
                return _page(candidate)
            return FileResponse(candidate)
        for folder in (path, first):
            page = _inside(root, folder)
            if page is not None and (page / "index.html").is_file():
                return _page(page / "index.html")
        return _page(index)


def _inside(root: Path, path: str) -> Path | None:
    """`path` resolved under `root`, or None when it points outside the site."""
    candidate = (root / path).resolve()
    return candidate if candidate.is_relative_to(root) else None


def _page(page: Path) -> Response:
    if not page.is_file():
        return PlainTextResponse(_NOT_BUILT)
    # Pages name hashed assets, so they must never be cached across rebuilds.
    return FileResponse(page, headers={"Cache-Control": "no-cache"})
