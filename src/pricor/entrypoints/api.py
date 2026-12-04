"""The HTTP API lives in `pricor.entrypoints.http`; this module keeps the old import path working."""

from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import _question

__all__ = ["ApiDependencies", "_question", "create_app"]
