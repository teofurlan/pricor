"""Composition root: wires real adapters into the API.

Environment variables:

    PRICOR_MODEL_PROVIDER  ollama | gemini | openrouter    (default ollama)
    PRICOR_OLLAMA_URL      base URL of the Ollama server   (default http://localhost:11434)
    PRICOR_OLLAMA_MODEL    model name                      (default gemma4:e4b)
    PRICOR_OLLAMA_TIMEOUT  seconds per model call          (default 180)
    PRICOR_GEMINI_API_KEY  Google AI Studio API key        (required when provider is gemini)
    PRICOR_GEMINI_MODEL    Gemini/Gemma chat model         (default gemma-4-26b-a4b-it)
    PRICOR_GEMINI_EMBED_MODEL Gemini embedding model       (default gemini-embedding-001)
    PRICOR_GEMINI_TIMEOUT  seconds per Gemini model call   (default 60)
    PRICOR_OPENROUTER_API_KEY OpenRouter API key           (required when provider is openrouter)
    PRICOR_OPENROUTER_MODEL chat model; it must read images, support structured output and let
                           reasoning be turned off         (default openai/gpt-6-luna)
    PRICOR_OPENROUTER_EMBED_MODEL embedding model          (default google/gemini-embedding-001)
    PRICOR_OPENROUTER_TIMEOUT seconds per OpenRouter call  (default 60)
    PRICOR_DEMO            enable demo mode: 1/true/yes    (default false)
    PRICOR_PRELOAD_MODELS  load Laya in the background at startup: 1/true/yes (default false)
    PRICOR_EMBED_MODEL     embedding model                 (default bge-m3)
    PRICOR_MEMORY_TOP_K    memories retrieved for Gemma    (default 3)
    PRICOR_DB              path of the SQLite file          (default: see `database_path_from_env`)
    PRICOR_LAYA_MODEL      folder of the fine-tuned Laya model (default models/laya-pricor)
    PRICOR_LAYA_DEVICE     auto | cpu | cuda               (default auto: CUDA when available)
    PRICOR_CALIBRATION     thresholds file (default: the calibrated one shipped in this package)
    PRICOR_FX_RATE_TYPE    rate type suggested for currency conversion, and used to
                           compare products (default oficial)
    PRICOR_FX_TIMEOUT      seconds per DolarAPI request      (default 10)
    PRICOR_WORKSPACES_DIR  turn on private workspaces (hosted demo): folder of one SQLite file
                           per visitor; PRICOR_DB is then unused       (default: off, one database)
    PRICOR_WORKSPACES_BUCKET Google Cloud Storage bucket to back up and restore workspace SQLite
                           files and the daily usage totals across restarts; workspaces without
                           an account are deleted from it after 90 days without use
                                                                       (default: off, local disk only)
    PRICOR_ADMIN_EMAIL     Google account allowed to read the usage totals at `GET /usage`;
                           needs PRICOR_GOOGLE_CLIENT_ID      (default: off)
    PRICOR_WORKSPACES_MAX_OPEN workspaces kept open in memory, least recently used closed first
                           (default 16)
    PRICOR_GOOGLE_CLIENT_ID OAuth client ID for optional "Continue with Google" workspace linking
                           (default: off)
    PRICOR_SMTP_HOST       SMTP server host for password reset emails (default: unset, logs link)
    PRICOR_SMTP_PORT       SMTP port (default 587)
    PRICOR_SMTP_FROM       From address for password reset emails (required with PRICOR_SMTP_HOST)
    PRICOR_SMTP_USER       SMTP username (optional)
    PRICOR_SMTP_PASSWORD   SMTP password (optional)
    PRICOR_SMTP_TLS        starttls | ssl | none (default starttls)
    PRICOR_SMTP_TIMEOUT    seconds per SMTP connection (default 10)
    PRICOR_PUBLIC_URL      canonical public origin for password reset links (required when
                           PRICOR_SMTP_HOST is set; default: request host locally)
    PRICOR_RATE_LIMIT_RPM  per-IP requests/min for general API and public endpoints
                           (default 120 in hosted mode, 0 = off locally)
    PRICOR_RATE_LIMIT_HEAVY_RPM per-IP requests/min for model/upload/warm-up/workspace creation
                           (default 30, capped at PRICOR_RATE_LIMIT_RPM)
    PRICOR_TRUSTED_PROXIES trusted reverse-proxy hops used from the right of X-Forwarded-For
                           (default 1 in hosted mode, 0 locally)

Run with: uv run uvicorn pricor.entrypoints.wiring:app_from_env --factory
"""

import ipaddress
import logging
import math
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

from starlette.types import ASGIApp

from pricor.usage.adapters.file_usage_totals import FileUsageTotals
from pricor.usage.adapters.gcs_usage_totals import GcsUsageTotals
from pricor.usage.application.read_usage import ReadUsage
from pricor.usage.application.record_usage import RecordUsage
from pricor.usage.ports.usage_totals import UsageTotals
from pricor.importing.adapters.dolarapi_provider import DEFAULT_TIMEOUT_SECONDS as FX_TIMEOUT
from pricor.importing.adapters.dolarapi_provider import DolarApiProvider
from pricor.shared.adapters.gemini_client import (
    DEFAULT_MODEL as DEFAULT_GEMINI_MODEL,
    DEFAULT_TIMEOUT_SECONDS as DEFAULT_GEMINI_TIMEOUT_SECONDS,
    GeminiChatClient,
)
from pricor.shared.adapters.openrouter_client import (
    DEFAULT_MODEL as DEFAULT_OPENROUTER_MODEL,
    OpenRouterChatClient,
)
from pricor.shared.adapters.openrouter_http import (
    DEFAULT_TIMEOUT_SECONDS as DEFAULT_OPENROUTER_TIMEOUT_SECONDS,
)
from pricor.memory.adapters.openrouter_embedder import (
    DEFAULT_MODEL as DEFAULT_OPENROUTER_EMBED_MODEL,
    OpenRouterEmbedder,
)
from pricor.memory.adapters.gemini_embedder import (
    DEFAULT_MODEL as DEFAULT_GEMINI_EMBED_MODEL,
    GeminiEmbedder,
)
from pricor.importing.adapters.gemma_advisor import GemmaPlanAdvisor
from pricor.assistant.adapters.gemma_assistant import GemmaAssistant
from pricor.importing.adapters.gemma_classifier import GemmaColumnClassifier
from pricor.importing.adapters.gemma_price_list_classifier import GemmaPriceListClassifier
from pricor.export.adapters.gemma_output_format import GemmaOutputFormat
from pricor.importing.adapters.gemma_question_helper import GemmaQuestionHelper
from pricor.workspaces.adapters.google_auth import GoogleOidcVerifier
from pricor.workspaces.adapters.password_reset_mailer import (
    LogPasswordResetMailer,
    SmtpConfig,
    SmtpPasswordResetMailer,
    SmtpTlsMode,
)
from pricor.importing.adapters.heuristic_classifier import HeuristicColumnClassifier
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.pdf_price_list_reader import PdfPriceListReader
from pricor.importing.adapters.pdf_table_reader import PdfTableReader
from pricor.importing.adapters.laya_classifier import (
    DEFAULT_MODEL_PATH,
    DEVICES,
    LayaColumnClassifier,
    laya_unavailable_reason,
)
from pricor.shared.adapters.ollama_client import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT_SECONDS,
    OllamaClient,
)
from pricor.memory.adapters.ollama_embedder import DEFAULT_MODEL as DEFAULT_EMBED_MODEL
from pricor.memory.adapters.ollama_embedder import OllamaEmbedder
from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.price_report.adapters.report_csv_exporter import ReportCsvExporter
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.price_report.adapters.report_xlsx_exporter import ReportXlsxExporter
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.memory.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.application.cascade import (
    UNCALIBRATED_THRESHOLD,
    AgreementStage,
    ClassifierStage,
    Member,
    Stage,
)
from pricor.export.application.export_import import ExportImport
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.memory.application.manage_memory import ManageMemory
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.export.application.manage_preferences import ManagePreferences
from pricor.export.application.manage_standard_columns import ManageStandardColumns
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup
from pricor.price_report.application.recent_activity import RecentActivity
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.store_update.adapters.tiendanube_export_reader import TiendanubeExportReader
from pricor.store_update.adapters.tiendanube_update_writer import TiendanubeUpdateWriter
from pricor.store_update.application.link_store_products import LinkStoreProducts
from pricor.store_update.application.match_store_export import MatchStoreExport
from pricor.store_update.application.prepare_store_update import PrepareStoreUpdate
from pricor.suppliers.adapters.sqlite_supplier_store import SqliteSupplierStore
from pricor.suppliers.application.manage_suppliers import ManageSuppliers
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.comparison.adapters.gemma_differences import GemmaDifferenceReader
from pricor.comparison.adapters.sqlite_comparison_store import (
    SqliteComparedProductStore,
    SqliteSupplierLists,
)
from pricor.comparison.application.compare_products import CompareProducts
from pricor.comparison.application.comment_candidates import CommentCandidates
from pricor.comparison.application.manage_compared_products import ManageComparedProducts
from pricor.comparison.application.report_cheapest_changes import ReportCheapestChanges
from pricor.comparison.application.search_products import SearchProducts
from pricor.comparison.application.suggest_candidates import SuggestCandidates
from pricor.domain.fx import MARKET_RATE_TYPES
from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.calibration_file import DEFAULT_CALIBRATION_PATH, load_calibration
from pricor.entrypoints.rate_limit import (
    DEFAULT_GENERAL_RPM,
    DEFAULT_HEAVY_RPM,
    RateLimitConfig,
    RateLimitMiddleware,
)
from pricor.entrypoints.web_app import DEFAULT_WEB_DIST
from pricor.entrypoints.workspace_accounts import WorkspaceAccountStore
from pricor.entrypoints.workspaces import (
    DEFAULT_MAX_OPEN,
    OpenWorkspace,
    WorkspaceRegistry,
    create_workspace_app,
)
from pricor.shared.ports.chat_client import ChatClient
from pricor.memory.ports.embedder import Embedder
from pricor.workspaces.application.expire_anonymous_workspaces import ExpireAnonymousWorkspaces
from pricor.workspaces.ports.workspace_backup import NoWorkspaceBackup, WorkspaceBackup


def ollama_client_from_env(env: Mapping[str, str]) -> OllamaClient:
    try:
        timeout = float(env.get("PRICOR_OLLAMA_TIMEOUT", DEFAULT_TIMEOUT_SECONDS))
    except ValueError as error:
        raise ValueError("PRICOR_OLLAMA_TIMEOUT must be a number of seconds") from error
    return OllamaClient(
        base_url=env.get("PRICOR_OLLAMA_URL", DEFAULT_BASE_URL),
        model=env.get("PRICOR_OLLAMA_MODEL", DEFAULT_MODEL),
        timeout=timeout,
    )


def gemini_client_from_env(env: Mapping[str, str]) -> GeminiChatClient:
    api_key = env.get("PRICOR_GEMINI_API_KEY")
    if not api_key or not api_key.strip():
        raise ValueError("PRICOR_GEMINI_API_KEY is required when PRICOR_MODEL_PROVIDER is 'gemini'")
    try:
        timeout = float(env.get("PRICOR_GEMINI_TIMEOUT", DEFAULT_GEMINI_TIMEOUT_SECONDS))
    except ValueError as error:
        raise ValueError("PRICOR_GEMINI_TIMEOUT must be a number of seconds") from error
    return GeminiChatClient(
        api_key=api_key.strip(),
        model=env.get("PRICOR_GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        timeout=timeout,
    )


def openrouter_client_from_env(env: Mapping[str, str]) -> OpenRouterChatClient:
    api_key = (env.get("PRICOR_OPENROUTER_API_KEY") or "").strip()
    if not api_key:
        raise ValueError(
            "PRICOR_OPENROUTER_API_KEY is required when PRICOR_MODEL_PROVIDER is 'openrouter'"
        )
    try:
        timeout = float(env.get("PRICOR_OPENROUTER_TIMEOUT", DEFAULT_OPENROUTER_TIMEOUT_SECONDS))
    except ValueError as error:
        raise ValueError("PRICOR_OPENROUTER_TIMEOUT must be a number of seconds") from error
    return OpenRouterChatClient(
        api_key=api_key,
        model=env.get("PRICOR_OPENROUTER_MODEL") or DEFAULT_OPENROUTER_MODEL,
        timeout=timeout,
    )


PROVIDERS = ("ollama", "gemini", "openrouter")
HOSTED_PROVIDERS = ("gemini", "openrouter")


def model_provider_from_env(env: Mapping[str, str]) -> str:
    """`PRICOR_MODEL_PROVIDER`, ignoring case and spaces; blank or unset means `ollama`."""
    provider = (env.get("PRICOR_MODEL_PROVIDER") or "").strip().lower() or "ollama"
    if provider not in PROVIDERS:
        raise ValueError(
            f"PRICOR_MODEL_PROVIDER must be one of: {', '.join(PROVIDERS)}; got {provider!r}"
        )
    return provider


def chat_client_from_env(env: Mapping[str, str]) -> ChatClient:
    provider = model_provider_from_env(env)
    if provider == "gemini":
        return gemini_client_from_env(env)
    if provider == "openrouter":
        return openrouter_client_from_env(env)
    return ollama_client_from_env(env)


def embedder_from_env(env: Mapping[str, str], chat_client: ChatClient) -> Embedder:
    """The memory embedder for the same provider, sharing the chat client's server and timeout."""
    if isinstance(chat_client, GeminiChatClient):
        return GeminiEmbedder(
            api_key=env.get("PRICOR_GEMINI_API_KEY", "").strip(),
            model=env.get("PRICOR_GEMINI_EMBED_MODEL", DEFAULT_GEMINI_EMBED_MODEL),
            timeout=chat_client.timeout,
            base_url=chat_client.base_url,
        )
    if isinstance(chat_client, OpenRouterChatClient):
        return OpenRouterEmbedder(
            api_key=env.get("PRICOR_OPENROUTER_API_KEY", "").strip(),
            model=env.get("PRICOR_OPENROUTER_EMBED_MODEL") or DEFAULT_OPENROUTER_EMBED_MODEL,
            timeout=chat_client.timeout,
            base_url=chat_client.base_url,
        )
    if isinstance(chat_client, OllamaClient):
        return OllamaEmbedder(
            base_url=chat_client.base_url,
            model=env.get("PRICOR_EMBED_MODEL", DEFAULT_EMBED_MODEL),
            timeout=chat_client.timeout,
        )
    raise TypeError(f"no embedder for chat client {type(chat_client).__name__}")


def demo_from_env(env: Mapping[str, str]) -> bool:
    val = env.get("PRICOR_DEMO", "").strip().lower()
    return val in ("1", "true", "yes")


def preload_from_env(env: Mapping[str, str]) -> bool:
    return env.get("PRICOR_PRELOAD_MODELS", "").strip().lower() in ("1", "true", "yes")


def preload_warm_up(stages: list[Stage]) -> Callable[[], None] | None:
    """Warm up the Laya classifier through the existing stage, or None when Laya cannot run."""
    for stage in stages:
        if stage.skipped_reason is not None:
            continue
        members = (
            [stage.classifier]
            if isinstance(stage, ClassifierStage)
            else [stage.first.classifier, stage.second.classifier]
        )
        for classifier in members:
            if isinstance(classifier, LayaColumnClassifier):
                return classifier.warm_up
    return None


def laya_settings_from_env(env: Mapping[str, str]) -> tuple[Path, str]:
    """Where the fine-tuned Laya model lives and the device it runs on."""
    device = env.get("PRICOR_LAYA_DEVICE", "auto")
    if device not in DEVICES:
        raise ValueError(f"PRICOR_LAYA_DEVICE must be one of: {', '.join(DEVICES)}")
    return Path(env.get("PRICOR_LAYA_MODEL") or DEFAULT_MODEL_PATH), device


DEFAULT_ORDER = "laya>gemma"
STAGE_NAMES = ("agreement", "laya", "heuristics", "gemma")


def build_stages(
    env: Mapping[str, str],
    client: ChatClient,
    laya_unavailable_reason: Callable[[Path], str | None] = laya_unavailable_reason,
) -> list[Stage]:
    """The classification cascade in the order the calibration file decided, then the user.

    The shipped order lives in `thresholds.json` (`cascade_order`, chosen on the validation set);
    without one it is Laya, then Gemma. When the `laya` extra or the fine-tuned model is missing
    the Laya stage is kept but marked skipped (the session shows why), and the keyword heuristics
    take its place as the first local stage so the app still proposes roles. An `agreement` stage
    (heuristics and Laya must pick the same role) is only built when it has a calibrated
    threshold.
    """
    model_path, device = laya_settings_from_env(env)
    reason = laya_unavailable_reason(model_path)
    calibration = load_calibration(Path(env.get("PRICOR_CALIBRATION") or DEFAULT_CALIBRATION_PATH))
    order = (calibration.cascade_order or DEFAULT_ORDER).split(">")
    unknown = [name for name in order if name not in STAGE_NAMES]
    if unknown:
        raise ValueError(f"cascade_order names unknown stages {unknown}; known: {', '.join(STAGE_NAMES)}")

    laya = LayaColumnClassifier(model_path, device)
    heuristics = HeuristicColumnClassifier()
    # The shipped threshold was calibrated on the local model.
    is_hosted_without_explicit_cal = (
        model_provider_from_env(env) in HOSTED_PROVIDERS and not env.get("PRICOR_CALIBRATION")
    )

    def classifier_stage(name: str, classifier, skipped_reason: str | None = None) -> ClassifierStage:
        if name == "gemma" and is_hosted_without_explicit_cal:
            return ClassifierStage(name, classifier, UNCALIBRATED_THRESHOLD, False, skipped_reason)
        threshold, calibrated = calibration.threshold_for(name)
        return ClassifierStage(name, classifier, threshold, calibrated, skipped_reason)

    stages: list[Stage] = []
    for name in order:
        if name == "agreement":
            threshold, calibrated = calibration.threshold_for(name)
            if calibrated:
                stages.append(
                    AgreementStage(
                        name, Member("heuristics", heuristics), Member("laya", laya), threshold, True, reason
                    )
                )
        elif name == "laya":
            stages.append(classifier_stage(name, laya, reason))
            if reason is not None and "heuristics" not in order:
                stages.append(classifier_stage("heuristics", heuristics))
        elif name == "heuristics":
            stages.append(classifier_stage(name, heuristics))
        else:
            stages.append(classifier_stage(name, GemmaColumnClassifier(client)))
    return stages


def fx_settings_from_env(env: Mapping[str, str]) -> tuple[str, float]:
    """The suggested rate type and the DolarAPI timeout; bad values stop the startup."""
    rate_type = env.get("PRICOR_FX_RATE_TYPE", "oficial")
    if rate_type not in MARKET_RATE_TYPES:
        raise ValueError(
            f"PRICOR_FX_RATE_TYPE must be one of: {', '.join(MARKET_RATE_TYPES)}"
        )
    try:
        timeout = float(env.get("PRICOR_FX_TIMEOUT", FX_TIMEOUT))
    except ValueError as error:
        raise ValueError("PRICOR_FX_TIMEOUT must be a number of seconds") from error
    return rate_type, timeout


def database_path_from_env(env: Mapping[str, str]) -> Path:
    """Where the SQLite file lives.

    `PRICOR_DB` wins. Otherwise a per-user data directory: `%LOCALAPPDATA%/Pricor`
    on Windows, `$XDG_DATA_HOME/pricor` elsewhere when it is set, and
    `./pricor.db` when neither is available.
    """
    if env.get("PRICOR_DB"):
        return Path(env["PRICOR_DB"])
    if env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "Pricor" / "pricor.db"
    if env.get("XDG_DATA_HOME"):
        return Path(env["XDG_DATA_HOME"]) / "pricor" / "pricor.db"
    return Path("pricor.db")


def memory_top_k_from_env(env: Mapping[str, str]) -> int:
    raw = env.get("PRICOR_MEMORY_TOP_K", "3")
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError("PRICOR_MEMORY_TOP_K must be a positive integer") from error
    if value <= 0:
        raise ValueError("PRICOR_MEMORY_TOP_K must be a positive integer")
    return value


@dataclass(frozen=True)
class SharedServices:
    """What every workspace shares: the model client, embedder, cascade and settings."""

    provider: str
    client: ChatClient
    stages: list[Stage]
    embedder: Embedder
    rate_type: str
    fx_timeout: float
    memory_top_k: int
    demo: bool
    warm_up: Callable[[], None] | None


def shared_services_from_env(env: Mapping[str, str]) -> SharedServices:
    client = chat_client_from_env(env)
    rate_type, fx_timeout = fx_settings_from_env(env)
    stages = build_stages(env, client)
    return SharedServices(
        provider=model_provider_from_env(env),
        client=client,
        stages=stages,
        embedder=embedder_from_env(env, client),
        rate_type=rate_type,
        fx_timeout=fx_timeout,
        memory_top_k=memory_top_k_from_env(env),
        demo=demo_from_env(env),
        warm_up=preload_warm_up(stages) if preload_from_env(env) else None,
    )


def with_default_exports(dependencies: ApiDependencies) -> ApiDependencies:
    """The dependencies with CSV and XLSX downloads over the use case, unless exports were given."""
    if dependencies.exports is not None:
        return dependencies
    output_format = dependencies.output_format
    csv_exporter = CsvExporter()
    exports = ExportImport(
        dependencies.use_case.get, [csv_exporter, XlsxExporter()],
        output_format=output_format.store if output_format else None,
        as_approved=lambda session_id: dependencies.use_case.as_approved(session_id), previewer=csv_exporter,
    )
    return replace(dependencies, exports=exports)


def database_dependencies(
    database: SqliteDatabase,
    shared: SharedServices,
    *,
    web_dist: Path | None = None,
    warm_up: Callable[[], None] | None = None,
) -> ApiDependencies:
    """The API over one database (the local one, or one visitor's workspace)."""
    client = shared.client
    price_list_classifier = GemmaPriceListClassifier(client)
    memory = ManageMemory(
        SqliteMemoryStore(database, shared.embedder.model), shared.embedder, database.sessions.get
    )
    rates = DolarApiProvider(cache=database.fx_quotes, timeout=shared.fx_timeout)
    use_case = ReuseSupplierPlan(
        FileSpreadsheetReader(
            pdf_reader=PdfPriceListReader(
                vision_client=client, price_list_classifier=price_list_classifier
            )
        ),
        database.sessions,
        shared.stages,
        GemmaPlanAdvisor(client),
        plans=database.plans,
        approvals=database,
        fx=rates,
        default_fx_rate_type=shared.rate_type,
        memory=memory,
        memory_top_k=shared.memory_top_k,
        output_formats=database.output_format,
        supplier_markups=database.supplier_markups,
        standard_columns=database.standard_columns,
        parallel_cascade=shared.provider in HOSTED_PROVIDERS,
        price_list_classifier=price_list_classifier,
    )
    compared_products = SqliteComparedProductStore(database)
    supplier_lists = SqliteSupplierLists(database)
    candidates = SuggestCandidates(supplier_lists)
    comparison = CompareProducts(compared_products, supplier_lists, rates, shared.rate_type)
    reports = ReportPriceChanges(
        use_case.get, database.history, [ReportCsvExporter(), ReportXlsxExporter()]
    )
    store_match = MatchStoreExport(
        use_case.get, TiendanubeExportReader(), database.output_format, database.supplier_markups,
        database.store_links,
    )  # fmt: skip
    return with_default_exports(ApiDependencies(
        use_case,
        web_dist=web_dist,
        reports=reports,
        activity=RecentActivity(database.history),
        memory=memory,
        memory_top_k=shared.memory_top_k,
        question_helper=GemmaQuestionHelper(client),
        assistant=GemmaAssistant(client),
        history=database.history,
        output_format=ManageOutputFormat(
            FileSpreadsheetReader(), database.output_format, HeuristicOutputFormat(),
            GemmaOutputFormat(client), pdf_reader=PdfTableReader(),
            style_reader=OpenpyxlTemplateStyleReader(),
        ),
        standard_columns=ManageStandardColumns(database.standard_columns),
        supplier_markup=ManageSupplierMarkup(database.supplier_markups, database.output_format),
        suppliers=ManageSuppliers(
            SqliteSupplierStore(database, forget_session=database.sessions.forget),
            database.output_format,
        ),
        compared_products=ManageComparedProducts(compared_products, supplier_lists),
        comparison=comparison,
        cheapest_changes=ReportCheapestChanges(
            compared_products, supplier_lists, database.history,
            use_case.get, use_case.as_approved, comparison,
        ),
        candidates=candidates,
        candidate_comments=CommentCandidates(candidates, GemmaDifferenceReader(client)),
        product_search=SearchProducts(supplier_lists),
        preferences=ManagePreferences(database.preferences),
        store_match=store_match,
        store_update=PrepareStoreUpdate(store_match, TiendanubeUpdateWriter()),
        store_links=LinkStoreProducts(use_case.get, database.store_links),
        model_provider=shared.provider,
        demo=shared.demo,
        warm_up=warm_up,
        plans=database.plans,
    ))


def dependencies_from_env(env: Mapping[str, str]) -> ApiDependencies:
    shared = shared_services_from_env(env)
    return database_dependencies(
        SqliteDatabase(database_path_from_env(env)), shared,
        web_dist=DEFAULT_WEB_DIST, warm_up=shared.warm_up,
    )


def workspaces_dir_from_env(env: Mapping[str, str]) -> Path | None:
    value = env.get("PRICOR_WORKSPACES_DIR", "").strip()
    return Path(value) if value else None


def workspaces_max_open_from_env(env: Mapping[str, str]) -> int:
    raw = env.get("PRICOR_WORKSPACES_MAX_OPEN", "").strip()
    if not raw:
        return DEFAULT_MAX_OPEN
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError("PRICOR_WORKSPACES_MAX_OPEN must be a whole number of at least 1")
    return value


def workspace_backup_from_env(env: Mapping[str, str]) -> WorkspaceBackup:
    bucket = env.get("PRICOR_WORKSPACES_BUCKET", "").strip()
    if bucket:
        from pricor.workspaces.adapters.gcs_workspace_backup import GcsWorkspaceBackup
        return GcsWorkspaceBackup(bucket)
    return NoWorkspaceBackup()


def usage_totals_from_env(env: Mapping[str, str], directory: Path) -> UsageTotals:
    bucket = env.get("PRICOR_WORKSPACES_BUCKET", "").strip()
    if bucket:
        return GcsUsageTotals(bucket)
    return FileUsageTotals(directory / "_usage.json")


def admin_email_from_env(env: Mapping[str, str], google_client_id: str | None) -> str | None:
    value = env.get("PRICOR_ADMIN_EMAIL", "").strip()
    if not value:
        return None
    if google_client_id is None:
        raise ValueError("PRICOR_GOOGLE_CLIENT_ID is required when PRICOR_ADMIN_EMAIL is set")
    return value


def google_client_id_from_env(env: Mapping[str, str]) -> str | None:
    value = env.get("PRICOR_GOOGLE_CLIENT_ID", "").strip()
    return value or None


_PUBLIC_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _is_valid_public_hostname(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        pass
    lowered = hostname.lower()
    if not lowered or len(lowered) > 253 or lowered.endswith("."):
        return False
    labels = lowered.split(".")
    if labels[-1].isdigit():
        return False
    return all(_PUBLIC_HOST_LABEL.fullmatch(label) is not None for label in labels)


def public_url_from_env(env: Mapping[str, str]) -> str | None:
    raw = env.get("PRICOR_PUBLIC_URL", "").strip()
    if not raw:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ValueError("PRICOR_PUBLIC_URL must not contain whitespace or control characters")
    parsed = urlsplit(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("PRICOR_PUBLIC_URL must start with http:// or https://")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("PRICOR_PUBLIC_URL must not include credentials")
    if not parsed.hostname or not _is_valid_public_hostname(parsed.hostname):
        raise ValueError("PRICOR_PUBLIC_URL must include a valid host name")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("PRICOR_PUBLIC_URL must be an origin without path, query, or fragment")
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("PRICOR_PUBLIC_URL has an invalid port") from error
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    netloc = f"{host}:{port}" if port is not None else host
    return f"{parsed.scheme}://{netloc}"


def _smtp_tls_from_env(env: Mapping[str, str]) -> SmtpTlsMode:
    raw = env.get("PRICOR_SMTP_TLS", "").strip().lower()
    if not raw or raw in ("starttls", "1", "true", "yes"):
        return "starttls"
    if raw == "ssl":
        return "ssl"
    if raw in ("none", "0", "false", "no"):
        return "none"
    raise ValueError("PRICOR_SMTP_TLS must be 'starttls', 'ssl', or 'none'")


def password_reset_mailer_from_env(
    env: Mapping[str, str],
) -> LogPasswordResetMailer | SmtpPasswordResetMailer:
    host = env.get("PRICOR_SMTP_HOST", "").strip()
    if not host:
        return LogPasswordResetMailer()
    from_address = env.get("PRICOR_SMTP_FROM", "").strip()
    if not from_address:
        raise ValueError("PRICOR_SMTP_FROM is required when PRICOR_SMTP_HOST is set")
    port_raw = env.get("PRICOR_SMTP_PORT", "").strip()
    if port_raw:
        try:
            port = int(port_raw)
        except ValueError as error:
            raise ValueError("PRICOR_SMTP_PORT must be a whole number between 1 and 65535") from error
    else:
        port = 587
    timeout_raw = env.get("PRICOR_SMTP_TIMEOUT", "").strip()
    if timeout_raw:
        try:
            timeout = float(timeout_raw)
        except ValueError as error:
            raise ValueError("PRICOR_SMTP_TIMEOUT must be a finite positive number of seconds") from error
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("PRICOR_SMTP_TIMEOUT must be a finite positive number of seconds")
    else:
        timeout = 10.0
    username = env.get("PRICOR_SMTP_USER", "").strip() or None
    password = env.get("PRICOR_SMTP_PASSWORD") or None
    config = SmtpConfig(
        host=host,
        from_address=from_address,
        port=port,
        username=username,
        password=password,
        tls=_smtp_tls_from_env(env),
        timeout=timeout,
    )
    return SmtpPasswordResetMailer(config)


def workspace_app_from_env(env: Mapping[str, str], directory: Path) -> ASGIApp:
    """Hosted demo: a private database per visitor, the models built once and shared."""
    shared = shared_services_from_env(env)

    def open_workspace(path: Path) -> OpenWorkspace:
        database = SqliteDatabase(path)
        return OpenWorkspace(create_app(database_dependencies(database, shared)), database.close)

    backup = workspace_backup_from_env(env)
    registry = WorkspaceRegistry(
        directory, open_workspace, backup, workspaces_max_open_from_env(env)
    )
    google_client_id = google_client_id_from_env(env)
    usage_totals = usage_totals_from_env(env, directory)
    record_usage = RecordUsage(usage_totals)
    accounts = WorkspaceAccountStore(directory, backup, record_usage=record_usage)
    google_verifier = GoogleOidcVerifier(google_client_id) if google_client_id else None
    admin_email = admin_email_from_env(env, google_client_id)
    read_usage = (
        ReadUsage(usage_totals, google_verifier, admin_email)
        if google_verifier and admin_email
        else None
    )
    mailer = password_reset_mailer_from_env(env)
    public_url = public_url_from_env(env)
    if isinstance(mailer, SmtpPasswordResetMailer):
        if public_url is None:
            raise ValueError("PRICOR_PUBLIC_URL is required when PRICOR_SMTP_HOST is set")
        if not public_url.startswith("https://"):
            raise ValueError("PRICOR_PUBLIC_URL must use https:// when PRICOR_SMTP_HOST is set")
    public = with_default_exports(ApiDependencies(
        ImportFirstTime(FileSpreadsheetReader(), InMemoryImportSessionRepository(), []),
        web_dist=DEFAULT_WEB_DIST,
        model_provider=shared.provider,
        demo=shared.demo,
        warm_up=shared.warm_up,
        google_client_id=google_client_id,
        record_usage=record_usage,
        read_usage=read_usage,
    ))
    return create_workspace_app(
        public,
        registry,
        accounts=accounts,
        google_verifier=google_verifier,
        mailer=mailer,
        public_url=public_url,
        expire=ExpireAnonymousWorkspaces(
            backup, accounts.linked_workspace_keys, registry.forget_local
        ),
    )


def _parse_int_env(env: Mapping[str, str], name: str, *, minimum: int, label: str) -> int | None:
    raw = env.get(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        value = minimum - 1
    if value < minimum:
        raise ValueError(f"{name} must be {label}")
    return value


def rate_limit_from_env(env: Mapping[str, str], *, hosted: bool) -> RateLimitConfig | None:
    """Per-IP rate-limit settings: enabled by default in hosted mode, off locally unless set."""
    general = _parse_int_env(
        env, "PRICOR_RATE_LIMIT_RPM", minimum=0, label="a non-negative whole number"
    )
    heavy = _parse_int_env(
        env, "PRICOR_RATE_LIMIT_HEAVY_RPM", minimum=1, label="a whole number of at least 1"
    )
    trusted = _parse_int_env(
        env, "PRICOR_TRUSTED_PROXIES", minimum=0, label="a non-negative whole number"
    )

    general_rpm = (DEFAULT_GENERAL_RPM if hosted else 0) if general is None else general
    if general_rpm == 0:
        return None
    heavy_rpm = min(DEFAULT_HEAVY_RPM, general_rpm) if heavy is None else heavy
    trusted_proxies = (1 if hosted else 0) if trusted is None else trusted
    return RateLimitConfig(
        general_rpm=general_rpm,
        heavy_rpm=heavy_rpm,
        trusted_proxies=trusted_proxies,
    )


def app_for_env(env: Mapping[str, str]) -> ASGIApp:
    directory = workspaces_dir_from_env(env)
    hosted = directory is not None
    app: ASGIApp = (
        workspace_app_from_env(env, directory)
        if directory is not None
        else create_app(dependencies_from_env(env))
    )
    rate_limit = rate_limit_from_env(env, hosted=hosted)
    if rate_limit is not None:
        return RateLimitMiddleware(app, rate_limit)
    return app


def configure_logging() -> None:
    """Send Pricor's INFO lines (stage timings, model loads) to stderr; uvicorn only sets up its own."""
    logger = logging.getLogger("pricor")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def app_from_env() -> ASGIApp:
    configure_logging()
    return app_for_env(os.environ)
