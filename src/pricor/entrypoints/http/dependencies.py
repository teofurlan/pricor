"""The collaborators the HTTP layer is built from."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pricor.comparison.application.compare_products import CompareProducts
from pricor.comparison.application.comment_candidates import CommentCandidates
from pricor.comparison.application.manage_compared_products import ManageComparedProducts
from pricor.comparison.application.report_cheapest_changes import ReportCheapestChanges
from pricor.comparison.application.search_products import SearchProducts
from pricor.comparison.application.suggest_candidates import SuggestCandidates
from pricor.usage.application.read_usage import ReadUsage
from pricor.export.application.export_import import ExportImport
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.memory.application.manage_memory import ManageMemory
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.export.application.manage_preferences import ManagePreferences
from pricor.export.application.manage_standard_columns import ManageStandardColumns
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup
from pricor.price_report.application.recent_activity import RecentActivity
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.entrypoints.http.uploads import MAX_UPLOAD_BYTES
from pricor.assistant.ports.assistant import AssistantModel
from pricor.importing.ports.plan_repository import PlanRepository
from pricor.shared.ports.price_history import PriceHistory
from pricor.importing.ports.question_helper import QuestionHelper
from pricor.shared.ports.spreadsheet import SpreadsheetReader
from pricor.store_update.application.link_store_products import LinkStoreProducts
from pricor.store_update.application.match_store_export import MatchStoreExport
from pricor.store_update.application.prepare_store_update import PrepareStoreUpdate
from pricor.suppliers.application.manage_suppliers import ManageSuppliers


@dataclass(frozen=True)
class ApiDependencies:
    use_case: ImportFirstTime
    max_upload_bytes: int = MAX_UPLOAD_BYTES
    upload_dir: Path | None = None  # parent for temporary uploads; the system default if None
    exports: ExportImport | None = None  # downloads; unavailable if None (wiring fills the default)
    web_dist: Path | None = None  # built web app to serve at `/`; API only if None
    reports: ReportPriceChanges | None = None  # price-change reports; unavailable if None
    memory: ManageMemory | None = None  # semantic memory; unavailable if None
    memory_top_k: int = 3  # retrieval count used by the later Gemma integration
    reader: SpreadsheetReader | None = None
    question_helper: QuestionHelper | None = None  # read-only model explanations; optional
    assistant: AssistantModel | None = None  # read-only in-app assistant model; optional
    history: PriceHistory | None = None  # price history; falls back to reports._history
    output_format: ManageOutputFormat | None = None  # one persistent store-wide template
    standard_columns: ManageStandardColumns | None = None  # changes to the standard file's columns
    supplier_markup: ManageSupplierMarkup | None = None  # markup per supplier; unavailable if None
    suppliers: ManageSuppliers | None = None  # supplier management; unavailable if None
    compared_products: ManageComparedProducts | None = None  # one product across suppliers
    comparison: CompareProducts | None = None  # its costs and the cheapest; both or neither
    cheapest_changes: ReportCheapestChanges | None = None  # what a new list changes in them
    candidates: SuggestCandidates | None = None  # rows of other suppliers; unavailable if None
    candidate_comments: CommentCandidates | None = None  # of a model on those rows; same
    product_search: SearchProducts | None = None  # rows of the approved lists; same
    preferences: ManagePreferences | None = None  # choices kept with the work; unavailable if None
    store_match: MatchStoreExport | None = None  # match with the shop's store; unavailable if None
    store_links: LinkStoreProducts | None = None  # links made by hand; unavailable if None
    store_update: PrepareStoreUpdate | None = None  # the file for the store; unavailable if None
    model_provider: str = "ollama"
    demo: bool = False
    warm_up: Callable[[], None] | None = None  # run once in the background at startup
    workspaces: bool = False  # private workspace per visitor (hosted demo); see workspaces.py
    warm_up_timeout: float = 120.0  # seconds `POST /warm-up` holds a request open for the load
    google_client_id: str | None = None  # optional OAuth client ID for Google Sign-In
    plans: PlanRepository | None = None  # saved supplier plans; falls back to use_case._plans
    activity: RecentActivity | None = None  # home-screen activity; unavailable if None
    record_usage: Callable[[str], None] | None = None  # daily usage totals; log lines only if None
    read_usage: ReadUsage | None = None  # `GET /usage` for the administrator; no route if None
