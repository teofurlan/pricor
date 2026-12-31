"""Port for the read-only in-app assistant (Issue #43).

The assistant guides users through the app and answers questions about uploaded
price lists, product history, price changes, the confirmed comparison of suppliers,
saved supplier plans and memories.
It never writes to sessions, plans, history, or memories, and it never performs
price math itself: every number and fact comes from deterministic queries.

It can propose rows to compare (`MatchProposal`), found without the model. Proposing saves nothing: only
the user confirms a pair, with the same request as the comparison screen.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pricor.domain.product_search import ProductMatches

MAX_MESSAGE_LENGTH = 500
MAX_REPLY_LENGTH = 1_500
MAX_HISTORY_TURNS = 6
MAX_FACTS = 24
MAX_QUERY_LENGTH = 120

AssistantScreen = Literal[
    "home",
    "upload",
    "header",
    "roles",
    "questions",
    "fx",
    "preview",
    "approved",
    "memory",
    "suppliers",
    "comparison",
    "output_format",
    "settings",
    "other",
]
ALLOWED_SCREENS: frozenset[str] = frozenset(
    {
        "home",
        "upload",
        "header",
        "roles",
        "questions",
        "fx",
        "preview",
        "approved",
        "memory",
        "suppliers",
        "comparison",
        "output_format",
        "settings",
        "other",
    }
)

AssistantIntent = Literal[
    "guide_step",
    "session_rows",
    "product_history",
    "price_changes",
    "supplier_comparison",
    "plan_or_memory",
    "general",
]
ALLOWED_INTENTS: tuple[AssistantIntent, ...] = (
    "guide_step",
    "session_rows",
    "product_history",
    "price_changes",
    "supplier_comparison",
    "plan_or_memory",
    "general",
)

CitationKind = Literal[
    "screen_guide",
    "session_row",
    "price_record",
    "comparison",
    "plan",
    "memory",
]

RowStatus = Literal["accepted", "rejected", "ignored", "raw"]


@dataclass(frozen=True)
class AssistantTurn:
    role: Literal["user", "model"]
    text: str


@dataclass(frozen=True)
class AssistantRequestContext:
    screen: AssistantScreen
    language: str
    session_id: str | None = None
    supplier_name: str | None = None


@dataclass(frozen=True)
class AssistantQueryPlan:
    intent: AssistantIntent
    product_query: str | None = None
    supplier_query: str | None = None
    row_number: int | None = None
    only_rejected: bool = False


@dataclass(frozen=True)
class AssistantCitation:
    id: str
    kind: CitationKind
    label: str
    detail: str
    supplier_name: str | None = None
    session_id: str | None = None
    file_name: str | None = None
    sheet_name: str | None = None
    row_number: int | None = None
    row_status: RowStatus | None = None
    supplier_code: str | None = None
    plan_version: int | None = None
    memory_id: str | None = None


@dataclass(frozen=True)
class AssistantFact:
    citation: AssistantCitation
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AssistantDraft:
    reply: str
    cited_ids: tuple[str, ...]


@dataclass(frozen=True)
class MatchProposal:
    """Rows of the lists that may be a product the user asked about and does not compare yet."""

    query: str
    rows: ProductMatches


@dataclass(frozen=True)
class AssistantReply:
    reply: str
    citations: tuple[AssistantCitation, ...]
    proposal: MatchProposal | None = None


class AssistantModel(Protocol):
    def plan(
        self,
        context: AssistantRequestContext,
        message: str,
        history: Sequence[AssistantTurn] = (),
    ) -> AssistantQueryPlan:
        """Classify the user's question into a closed intent and optional lookup filters.

        All context and conversation text is untrusted data. Raises `ModelError` on
        connectivity, timeout, or schema failures.
        """
        ...

    def answer(
        self,
        context: AssistantRequestContext,
        message: str,
        facts: Sequence[AssistantFact],
        history: Sequence[AssistantTurn] = (),
    ) -> AssistantDraft:
        """Phrase a grounded answer in `context.language` citing only IDs from `facts`.

        All context, facts, and conversation text are untrusted data. Raises
        `ModelError` on connectivity, timeout, or schema failures.
        """
        ...
