"""The HTTP API lives in `pricor.entrypoints.http`; this module keeps the old import path working.

`create_app` here fills in the default CSV and XLSX downloads (picked in `wiring.py`) when the
dependencies carry no exports, as the old single-module API did.
"""

from collections.abc import Callable

from fastapi import FastAPI

from pricor.entrypoints.http import app as http_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import _question
from pricor.entrypoints.wiring import with_default_exports


def create_app(
    dependencies: ApiDependencies, extra_routes: Callable[[FastAPI], None] | None = None
) -> FastAPI:
    return http_app.create_app(with_default_exports(dependencies), extra_routes)


__all__ = ["ApiDependencies", "_question", "create_app"]
