"""`GET /usage`: the daily totals for the administrator.

The Google ID token travels in the `Authorization` header, never in a cookie: a workspace
link gives no access, and another site cannot make the browser send it.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse, Response

from pricor.entrypoints.http.errors import _error
from pricor.usage.application.read_usage import NotAdministratorError, ReadUsage
from pricor.workspaces.ports.google_auth import InvalidGoogleTokenError

logger = logging.getLogger(__name__)


def build_router(read_usage: ReadUsage) -> APIRouter:
    router = APIRouter()

    def sign_in_required() -> Response:
        return _error(401, "sign_in_required", "sign in with Google to see the usage totals")

    @router.get("/usage")
    def usage(authorization: Annotated[str, Header()] = "") -> Response:
        scheme, _, credential = authorization.partition(" ")
        if scheme.lower() != "bearer" or not credential.strip():
            return sign_in_required()
        try:
            days = read_usage(credential.strip())
        except InvalidGoogleTokenError:
            return sign_in_required()
        except NotAdministratorError:
            return _error(403, "not_administrator", "this account cannot see the usage totals")
        except Exception as error:
            logger.warning("usage totals not read (%s)", type(error).__name__)
            return _error(503, "usage_unavailable", "the usage totals cannot be read right now")
        return JSONResponse({"days": days}, headers={"Cache-Control": "no-store"})

    return router
