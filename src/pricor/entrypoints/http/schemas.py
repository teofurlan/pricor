"""Request bodies of the HTTP API."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, StringConstraints

from pricor.domain.roles import ColumnRole
from pricor.assistant.ports.assistant import (
    MAX_HISTORY_TURNS as ASSISTANT_MAX_HISTORY_TURNS,
    MAX_MESSAGE_LENGTH as ASSISTANT_MAX_MESSAGE_LENGTH,
    MAX_REPLY_LENGTH as ASSISTANT_MAX_REPLY_LENGTH,
    AssistantScreen,
)
from pricor.importing.ports.question_helper import MAX_HISTORY_TURNS, MAX_MESSAGE_LENGTH, MAX_REPLY_LENGTH


class OutputMappingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[Annotated[str, StringConstraints(strict=True)]]


class OutputPricingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markup_percent: StrictStr | StrictInt | None = None
    round_up_to: StrictInt | None = None
    vat_percent: StrictStr | StrictInt | None = None


class SupplierMarkupBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier: StrictStr
    markup_percent: StrictStr | StrictInt | None  # required: null clears it


class SupplierRenameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier: StrictStr
    new_name: StrictStr


class SupplierMergeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: StrictStr
    target: StrictStr


class PresentationBody(BaseModel):
    """What the store buys from one supplier. The units have no default: the user confirms them."""

    model_config = ConfigDict(extra="forbid")

    supplier: StrictStr
    supplier_code: StrictStr
    description: Annotated[str, StringConstraints(strict=True, max_length=1000)]
    quantity: StrictInt | Annotated[str, StringConstraints(strict=True, max_length=20)]
    unit: StrictStr
    equivalent: bool = False


class CandidateCommentsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier: Annotated[str, StringConstraints(strict=True)]
    supplier_code: Annotated[str, StringConstraints(strict=True)]


class SeenCandidatesBody(BaseModel):
    """The candidates on screen: what they were asked with, and the `version` they came with."""

    model_config = ConfigDict(extra="forbid")

    supplier: StrictStr
    supplier_code: StrictStr
    version: Annotated[str, StringConstraints(strict=True, max_length=64)]


class ComparedProductBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strict=True, max_length=200)]
    presentations: list[PresentationBody] = Field(min_length=1, max_length=50)
    seen: SeenCandidatesBody | None = None


class ComparedProductNameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strict=True, max_length=200)]


class PreferencesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv_delimiter: StrictStr


class StoreVariantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    property: StrictStr
    value: StrictStr


class StoreItemBody(BaseModel):
    """A product or variant, named as `store-match` returns it."""

    model_config = ConfigDict(extra="forbid")

    url_id: Annotated[str, StringConstraints(strict=True, min_length=1)]
    variant: list[StoreVariantBody] = Field(max_length=10)


class StoreLinksBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_code: Annotated[str, StringConstraints(strict=True, min_length=1)]
    items: list[StoreItemBody] = Field(max_length=500)  # required: an empty list removes the links


class OutputStyleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_style: StrictStr


class OutputColumnBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strict=True)]
    source: Annotated[str, StringConstraints(strict=True)]
    template_index: int | None = None
    kind: Annotated[str, StringConstraints(strict=True)] | None = None


class OutputColumnsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[OutputColumnBody]


class StandardColumnBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: StrictStr
    visible: StrictBool
    name: StrictStr | None = None


class StandardColumnsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[StandardColumnBody]


class CombinedExportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_ids: list[Annotated[str, StringConstraints(strict=True)]]
    format: Annotated[str, StringConstraints(strict=True)]
    kind: Annotated[str, StringConstraints(strict=True)] = "products"
    delimiter: Annotated[str, StringConstraints(strict=True)] = "comma"


class HeaderBody(BaseModel):
    row_index: int | None


class RolesBody(BaseModel):
    roles: dict[int, ColumnRole]


class AnswerBody(BaseModel):
    question_id: str
    option: str
    confirmed: bool = False


class QuestionTurnBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "model"]
    text: Annotated[str, StringConstraints(strict=True, max_length=MAX_REPLY_LENGTH)]


class AskQuestionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[
        str,
        StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_LENGTH),
    ]
    history: list[QuestionTurnBody] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)


class AssistantTurnBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "model"]
    text: Annotated[str, StringConstraints(strict=True, max_length=ASSISTANT_MAX_REPLY_LENGTH)]


class ComparisonRateBody(BaseModel):
    """The rate chosen in the comparison, as `GET /compared-products` takes it."""

    model_config = ConfigDict(extra="forbid")

    rate_type: Annotated[str, StringConstraints(max_length=30)] | None = None
    side: Annotated[str, StringConstraints(max_length=30)] | None = None
    rate: Annotated[str, StringConstraints(max_length=30)] | None = None


class AskAssistantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[
        str,
        StringConstraints(
            strict=True,
            strip_whitespace=True,
            min_length=1,
            max_length=ASSISTANT_MAX_MESSAGE_LENGTH,
        ),
    ]
    screen: AssistantScreen = "other"
    language: Literal["en", "es"] = "es"
    session_id: (
        Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None
    supplier_name: (
        Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = None
    history: list[AssistantTurnBody] = Field(
        default_factory=list, max_length=ASSISTANT_MAX_HISTORY_TURNS
    )
    comparison_rate: ComparisonRateBody | None = None


class RateBody(BaseModel):
    rate: str


class ResolveRowsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["ignore_row", "ignore_by_reason", "edit_cell", "edit_by_reason", "restore_ignored"]
    row_number: int | None = None
    reason: str | None = None
    column_index: int | None = None
    value: str | None = None


class MemoryNoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    supplier_name: str | None = None


class AcceptedSuggestionMemoryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    question_id: str


class EditMemoryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
