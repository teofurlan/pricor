"""The store-wide output format: `/output-format`."""

import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response

from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.export.application.manage_standard_columns import ManageStandardColumns
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import output_format_body, standard_columns_body
from pricor.entrypoints.http.schemas import (
    OutputColumnsBody,
    OutputMappingBody,
    OutputPricingBody,
    OutputStyleBody,
    StandardColumnsBody,
)
from pricor.entrypoints.http.uploads import TEMPLATE_EXTENSIONS, _store_upload
from pricor.shared.ports.output_format import parse_decimal_text
from pricor.shared.ports.standard_columns import ColumnChoice


def parse_percent(value: str | int | None, name: str) -> Decimal | None:
    if value is None:
        return None
    percent = parse_decimal_text(str(value))
    if percent is None:
        raise InvalidInputError(f"{name} must be a plain number such as 30 or 12,5")
    return percent


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    def output_formats() -> ManageOutputFormat:
        if dependencies.output_format is None:
            raise InvalidOperationError("output format storage is not configured")
        return dependencies.output_format

    @router.post("/output-format", status_code=201)
    def upload_output_format(
        file: UploadFile = File(...), sheet: str | None = Form(None),
    ) -> dict[str, Any]:
        manager = output_formats()
        parent = None if dependencies.upload_dir is None else str(dependencies.upload_dir)
        directory = Path(tempfile.mkdtemp(prefix="pricor-template-", dir=parent))
        try:
            path = _store_upload(file, directory, dependencies.max_upload_bytes, TEMPLATE_EXTENSIONS)
            result = manager.upload(path, sheet or None, name=file.filename or path.name)
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return output_format_body(result)

    @router.get("/output-format")
    def get_output_format() -> dict[str, Any]:
        return output_format_body(output_formats().get())

    @router.put("/output-format/mapping")
    def confirm_output_format(body: OutputMappingBody) -> dict[str, Any]:
        return output_format_body(output_formats().confirm(body.sources))

    @router.put("/output-format/pricing")
    def set_output_pricing(body: OutputPricingBody) -> dict[str, Any]:
        markup = parse_percent(body.markup_percent, "markup_percent")
        vat = parse_percent(body.vat_percent, "vat_percent")
        return output_format_body(output_formats().set_pricing(markup, body.round_up_to, vat))

    @router.put("/output-format/style")
    def set_output_style(body: OutputStyleBody) -> dict[str, Any]:
        return output_format_body(output_formats().set_file_style(body.file_style))

    @router.put("/output-format")
    def define_output_format(body: OutputColumnsBody) -> dict[str, Any]:
        columns = [
            (column.name, column.source, column.template_index, column.kind) for column in body.columns
        ]
        return output_format_body(output_formats().define(columns))

    def standard_columns() -> ManageStandardColumns:
        if dependencies.standard_columns is None:
            raise InvalidOperationError("the choice of standard columns is not configured")
        return dependencies.standard_columns

    @router.get("/output-format/standard-columns")
    def get_standard_columns() -> dict[str, Any]:
        return standard_columns_body(standard_columns().get())

    @router.put("/output-format/standard-columns")
    def choose_standard_columns(body: StandardColumnsBody) -> dict[str, Any]:
        choices = [ColumnChoice(column.field, column.visible, column.name) for column in body.columns]
        return standard_columns_body(standard_columns().choose(choices))

    @router.delete("/output-format/standard-columns", status_code=204)
    def reset_standard_columns() -> Response:
        standard_columns().reset()
        return Response(status_code=204)

    @router.delete("/output-format", status_code=204)
    def delete_output_format() -> Response:
        output_formats().delete()
        return Response(status_code=204)

    return router
