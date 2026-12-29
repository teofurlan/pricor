"""The choices kept with the user's work: `/preferences`."""

from typing import Any

from fastapi import APIRouter

from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.schemas import PreferencesBody
from pricor.export.application.manage_preferences import ManagePreferences, Preferences
from pricor.shared.application.errors import InvalidOperationError


def _body(preferences: Preferences) -> dict[str, Any]:
    return {"csv_delimiter": preferences.csv_delimiter}


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    def manager() -> ManagePreferences:
        if dependencies.preferences is None:
            raise InvalidOperationError("preference storage is not configured")
        return dependencies.preferences

    @router.get("/preferences")
    def get_preferences() -> dict[str, Any]:
        return _body(manager().get())

    @router.put("/preferences")
    def set_preferences(body: PreferencesBody) -> dict[str, Any]:
        return _body(manager().set_csv_delimiter(body.csv_delimiter))

    return router
