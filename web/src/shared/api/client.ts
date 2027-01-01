import type { CsvDelimiter } from "../lib/csvDelimiter";
import { createAskAssistant, type AssistantApiClient } from "./assistant";
import { parseCsv } from "./csv";
import type {
  CheapestChanges,
  ColumnChoice,
  PreviewColumn,
  StandardColumns,
  OutputColumnDefinition,
  FileStyle,
  OutputFormat,
  OutputPricing,
  OutputSource,
  AskReply,
  AskTurn,
  AuthWorkspaceReply,
  CreateImportInput,
  ImportProgressStage,
  NotAPriceListDetails,
  ExportFormat,
  PreviewFilter,
  PreviewPage,
  PriceReport,
  Activity,
  ResolveRowsInput,
  ResolveRowsResult,
  RowContext,
  SessionState,
  ProductCandidates,
  ProductMatches,
  SavedComparedProduct,
  SeenCandidates,
  ComparisonRateChoice,
  CandidateComments,
  ComparisonTable,
  Presentation,
  ColumnRole,
  Memory,
  ServerConfig,
  SampleListing,
  StoreItemId, StoreReview,
  SupplierMarkup,
  SuppliersOverview,
  SupplierMergeResult,
  SupplierSummary,
  DailyTotals,
  FunnelEvent,
  GoogleResolution,
  GoogleWorkspaceReply,
  WorkspaceInfo,
} from "./types";
import { requestWarmUp } from "./warmUp";

export type { AskAssistantInput, AssistantApiClient, AssistantReply } from "./assistant";

/** A failed API call, normalized from the server's `{"error": {code, message}}` envelope. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  /** Extra facts some errors carry (today only `not_a_price_list`); absent for the rest. */
  readonly details?: NotAPriceListDetails;

  constructor(status: number, code: string, message: string, details?: NotAPriceListDetails) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    if (details) this.details = details;
  }
}

/** Which approved file: the products or the rejected-rows report. */
export type ExportFile = "products" | "rejected";

export interface ExportSheet {
  header: string[];
  rows: string[][];
  total: number;
}

export interface OutputPreviewSheet extends ExportSheet {
  /** The standard columns this list brings, hidden ones too; null with a format of the store's own. */
  columns?: PreviewColumn[] | null;
  /** The currencies of the selling prices in the whole file; null when it has none. */
  selling_price_currencies?: string[] | null;
}

export interface ApiClient {
  listSheets(file: File): Promise<string[]>;
  createImport(input: CreateImportInput): Promise<SessionState>;
  /** Streams per-stage progress over NDJSON when supported, falling back to plain JSON. */
  createImportWithProgress?(
    input: CreateImportInput,
    onStage: (stage: ImportProgressStage) => void,
  ): Promise<SessionState>;
  getImport(id: string): Promise<SessionState>;
  chooseHeader(id: string, rowIndex: number | null): Promise<SessionState>;
  setRoles(id: string, roles: Record<number, ColumnRole>): Promise<SessionState>;
  /** `confirmed` accepts one currency for a list that has rows in another one. */
  answer(id: string, questionId: string, option: string, confirmed?: boolean): Promise<SessionState>;
  /** Asks Gemma about one question. The reply only explains or suggests; it never answers. */
  askQuestion(id: string, questionId: string, message: string, history: AskTurn[]): Promise<AskReply>;
  /** Use a rate the user typed for this run (`1420,50` and `1420.50` both work). */
  setManualRate(id: string, rate: string): Promise<SessionState>;
  /** Ask the live source for the plan's rate again. */
  refreshRate(id: string): Promise<SessionState>;
  preview(
    id: string,
    offset: number,
    limit: number,
    filter?: Partial<PreviewFilter>,
    rowNumber?: number | null,
  ): Promise<PreviewPage>;
  getRowContext?(id: string, rowNumber: number, radius?: number): Promise<RowContext>;
  resolveRows?(id: string, input: ResolveRowsInput): Promise<ResolveRowsResult>;
  approve(id: string): Promise<SessionState>;
  /** What changed since the supplier's previous approved import; `threshold` is a ratio ("0.30"). */
  report(id: string, threshold?: string): Promise<PriceReport>;
  /** Approved imports newest first, with price changes against each supplier's previous one. */
  activity?(): Promise<Activity>;
  /** The compared products whose cheapest supplier this list changes, before or after signing it. */
  cheapestChanges?(id: string): Promise<CheapestChanges>;
  /** The same for the lists approved in the last 7 days, while each change still holds. */
  recentCheapestChanges?(): Promise<CheapestChanges>;
  getSample(id: string, limit?: number): Promise<{ header: string[]; rows: string[][]; row_numbers?: number[] }>;
  /** The start of the products file as signing the list now would leave it. */
  outputPreview?(id: string, limit: number): Promise<OutputPreviewSheet>;
  /** An approved file as written (CSV): its header, the first `limit` rows and the row count. */
  exportSheet(id: string, file: ExportFile, limit?: number): Promise<ExportSheet>;
  /** `delimiter` only changes CSV links; the default (comma) leaves the URL as it was. */
  exportUrl(id: string, format: ExportFormat, delimiter?: CsvDelimiter): string;
  rejectedUrl(id: string, format: ExportFormat, delimiter?: CsvDelimiter): string;
  reportUrl(id: string, threshold?: string, format?: ExportFormat, delimiter?: CsvDelimiter): string;
  config(): Promise<ServerConfig>;
}

/** The synthetic sample lists a visitor can try (`/samples`). */
export interface SampleApiClient {
  listSamples(): Promise<SampleListing[]>;
  /** The sample's file, ready to load into the upload form like a dropped one. */
  downloadSample(sample: SampleListing): Promise<File>;
}

/** Distinct suppliers with at least one approved plan in the active workspace (`/suppliers`). */
export interface SuppliersApiClient {
  listSuppliers(): Promise<string[]>;
}

/** The markup that replaces the store-wide one for a supplier's lists (`/suppliers/markup`). */
export interface SupplierMarkupApiClient {
  getSupplierMarkup(supplier: string): Promise<SupplierMarkup>;
  /** `markup` is text such as "45,5"; null goes back to the store-wide markup. */
  setSupplierMarkup(supplier: string, markup: string | null): Promise<SupplierMarkup>;
}

/** Manage saved suppliers: list with details, rename, merge duplicates, and delete. */
export interface SupplierManagementApiClient {
  listSupplierDetails(): Promise<SuppliersOverview>;
  renameSupplier(supplier: string, newName: string): Promise<SupplierSummary>;
  mergeSuppliers(source: string, target: string): Promise<SupplierMergeResult>;
  deleteSupplier(supplier: string): Promise<void>;
}

/** The products the user compares across suppliers (`/compared-products`). */
export interface ComparisonApiClient {
  /** Without `rate`, the server's usual one. It is not remembered: send it on every call. */
  compareProducts(rate?: ComparisonRateChoice): Promise<ComparisonTable>;
  /** Rows of the latest approved lists with every word of `text`, of one supplier or of all. */
  searchProducts(text: string, supplier?: string): Promise<ProductMatches>;
  /** Rows of the other suppliers that may be the same product as this one. */
  suggestCandidates(supplier: string, supplierCode: string): Promise<ProductCandidates>;
  /** What a model suggests that sets those rows apart. Slower, and it can fail on its own. */
  commentCandidates(supplier: string, supplierCode: string): Promise<CandidateComments>;
  /** With `seen`, a 409 `candidates_changed` if those rows are no longer the ones the lists give. */
  createComparedProduct(name: string, presentations: Presentation[], seen?: SeenCandidates): Promise<SavedComparedProduct>;
  renameComparedProduct(id: string, name: string): Promise<SavedComparedProduct>;
  deleteComparedProduct(id: string): Promise<void>;
  /** Adds the supplier, changes what the store buys from it, or confirms it again. */
  setPresentation(id: string, presentation: Presentation): Promise<SavedComparedProduct>;
  removePresentation(id: string, supplier: string): Promise<SavedComparedProduct>;
}

/** The choices kept with the account (`/preferences`); null while the user has not chosen. */
export interface PreferencesApiClient {
  getPreferences(): Promise<{ csv_delimiter: CsvDelimiter | null }>;
  setPreferences(preferences: { csv_delimiter: CsvDelimiter }): Promise<{ csv_delimiter: CsvDelimiter | null }>;
}

/** What a signed list would change in the shop's Tiendanube store. */
export interface StoreUpdateApiClient {
  /** `file` is the products CSV exported from the store; the server compares it and does not keep it. */
  matchStore(id: string, file: File): Promise<StoreReview>;
  /**
   * Makes `items` the only products linked by hand to a code of the list; none removes its links.
   * They are remembered for the supplier's next lists.
   */
  linkStoreItems(id: string, supplierCode: string, items: StoreItemId[]): Promise<void>;
  /**
   * The CSV to import in the store: the same `file` with only these new prices, by row of the file.
   * It is refused with `store_review_changed` when a price is not the one the review gives now.
   */
  updateStore(id: string, file: File, prices: Record<number, string>): Promise<{ blob: Blob; fileName: string }>;
}

/** What shows that the account's owner is the one asking, beyond a session left open. */
export type OwnerProof = { password?: string; credential?: string };

/** The visitor's private workspace: its personal link, which also sets the workspace cookie. */
export interface WorkspaceApiClient {
  workspace(): Promise<WorkspaceInfo>;
  /** The workspace the cookie points at, or null when there is none; never creates one. */
  currentWorkspace(): Promise<WorkspaceInfo | null>;
  /** Switch this browser to the workspace of a personal link's token (sets the cookie). */
  claimWorkspace(token: string): Promise<WorkspaceInfo>;
  /**
   * Called before every request that needs the workspace cookie; a returned promise is awaited, and
   * its rejection is the request's failure.
   */
  setRequestGate?(gate: () => Promise<void> | void): void;
  googleSignIn?(
    credential: string,
    resolution?: GoogleResolution,
    password?: string,
    termsVersion?: string,
  ): Promise<GoogleWorkspaceReply>;
  unlinkGoogleAccount?(): Promise<WorkspaceInfo>;
  signUp?(email: string, password: string, termsVersion: string): Promise<AuthWorkspaceReply>;
  signIn?(
    email: string,
    password: string,
    resolution?: GoogleResolution,
  ): Promise<AuthWorkspaceReply>;
  signOut?(): Promise<{ status: "signed_out" }>;
  /**
   * Changes the password of the signed-in account, or creates its first one. A change moves the
   * work to a new link and closes every other session.
   */
  setPassword?(token: string, newPassword: string, proof: OwnerProof): Promise<WorkspaceInfo>;
  /** Adds Google as a second way into the signed-in account. */
  linkGoogle?(token: string, credential: string, password: string): Promise<WorkspaceInfo>;
  /**
   * Deletes the workspace this browser uses and its account, for good. `token` is the one the page
   * showed; an account also needs its password or a new Google sign-in.
   */
  deleteWorkspace?(token: string, proof?: OwnerProof): Promise<{ status: "deleted" }>;
  requestPasswordReset?(email: string): Promise<{ status: "sent" }>;
  confirmPasswordReset?(token: string, password: string): Promise<{ status: "reset" }>;
}

export interface MemoryApiClient {
  listMemories(): Promise<Memory[]>;
  createMemoryNote(text: string, supplierName?: string): Promise<Memory>;
  rememberSuggestion(sessionId: string, questionId: string): Promise<Memory>;
  editMemory(id: string, text: string): Promise<Memory>;
  deleteMemory(id: string): Promise<void>;
}

/** The store-wide output format read from a template (`/output-format`). */
export interface OutputFormatApiClient {
  /** The stored format, or null when the standard columns apply. */
  getOutputFormat(): Promise<OutputFormat | null>;
  uploadOutputFormat(file: File): Promise<OutputFormat>;
  /** Every column's source in template order; the format is used only after this. */
  confirmOutputFormat(sources: OutputSource[]): Promise<OutputFormat>;
  /** Save exactly these columns, in this order, as the confirmed format. */
  defineOutputFormat(columns: OutputColumnDefinition[]): Promise<OutputFormat>;
  deleteOutputFormat(): Promise<void>;
  /** Sets or clears the store-wide pricing; percentages are text such as "30,5" and a null markup clears it all. */
  setOutputPricing(pricing: OutputPricing): Promise<OutputFormat>;
  /** Chooses the look of the XLSX file: Pricor's standard style or the template's. */
  setOutputStyle(fileStyle: FileStyle): Promise<OutputFormat>;
}

/** The store's changes to the standard columns, used while it has no format of its own (`/output-format/standard-columns`). */
export interface StandardColumnsApiClient {
  getStandardColumns(): Promise<StandardColumns>;
  /** The columns of one list, in the wanted order; what was changed about any other column stays. */
  chooseStandardColumns(columns: ColumnChoice[]): Promise<StandardColumns>;
  resetStandardColumns(): Promise<void>;
}

/** One file made from several approved imports (`POST /imports/combined-export`). */
export interface CombinedExportApiClient {
  /** The unified products or rejected-rows file of these approved sessions, in this order. */
  downloadCombined(sessionIds: string[], format: ExportFormat, kind: ExportFile, delimiter?: CsvDelimiter): Promise<{ blob: Blob; fileName: string }>;
}

/** The anonymous funnel record: which group of testers got how far (`POST /events`). */
export interface EventsApiClient {
  recordEvent(event: FunnelEvent, group: string | null): Promise<void>;
}

/** Asks the server to load its models now and keeps the request open meanwhile (`POST /warm-up`). */
export interface UsageApiClient {
  /** The daily totals, for the administrator's Google ID token. */
  usage(credential: string): Promise<{ days: DailyTotals }>;
}

export interface WarmUpApiClient {
  /** Fire-and-forget: resolves whatever happens, never rejects. */
  warmUp(): Promise<void>;
}

type Fetch = typeof fetch;

const IMPORT_STAGES = new Set<string>(["reading", "profiling", "classifying", "building_plan"]);

function buildImportForm({
  file,
  supplierName,
  sheet,
  language,
  forceFirstImport,
  note,
  continueAnyway,
}: CreateImportInput): FormData {
  const form = new FormData();
  form.set("file", file);
  form.set("supplier_name", supplierName);
  if (sheet?.trim()) form.set("sheet", sheet.trim());
  form.set("language", language);
  if (forceFirstImport) form.set("force_first_import", "true");
  if (note?.trim()) form.set("note", note.trim());
  if (continueAnyway) form.set("continue_anyway", "true");
  return form;
}

function errorFromEnvelope(
  status: number,
  envelope: { error?: { code?: string; message?: string; details?: unknown } } | null,
): ApiError {
  const error = envelope?.error;
  if (error?.code && error.message) {
    const details =
      error.details && typeof error.details === "object" && !Array.isArray(error.details)
        ? (error.details as NotAPriceListDetails)
        : undefined;
    return new ApiError(status, error.code, error.message, details);
  }
  return new ApiError(status, "unexpected_response", `The server answered ${status}.`);
}

async function fail(response: Response): Promise<never> {
  let envelope: { error?: { code?: string; message?: string; details?: unknown } } | null = null;
  try {
    envelope = await response.json();
  } catch {
    envelope = null;
  }
  throw errorFromEnvelope(response.status, envelope);
}

async function readImportStream(
  response: Response,
  onStage: (stage: ImportProgressStage) => void,
): Promise<SessionState> {
  let result: SessionState | null = null;

  const handleLine = (rawLine: string) => {
    const line = rawLine.trim();
    if (!line) return;
    let event: {
      type?: string;
      stage?: string;
      session?: SessionState;
      status?: number;
      error?: { code?: string; message?: string; details?: unknown };
    };
    try {
      event = JSON.parse(line);
    } catch {
      throw new ApiError(response.status, "unexpected_response", "The server returned invalid progress data.");
    }
    if (event.type === "stage" && typeof event.stage === "string" && IMPORT_STAGES.has(event.stage)) {
      onStage(event.stage as ImportProgressStage);
      return;
    }
    if (event.type === "result" && event.session) {
      result = event.session;
      return;
    }
    if (event.type === "error") {
      throw errorFromEnvelope(typeof event.status === "number" ? event.status : 500, { error: event.error });
    }
  };

  if (response.body && typeof response.body.getReader === "function") {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let newline = buffer.indexOf("\n");
        while (newline !== -1) {
          handleLine(buffer.slice(0, newline));
          buffer = buffer.slice(newline + 1);
          newline = buffer.indexOf("\n");
        }
      }
      buffer += decoder.decode();
      if (buffer.trim()) handleLine(buffer);
    } finally {
      reader.releaseLock();
    }
  } else {
    const text = await response.text();
    for (const line of text.split("\n")) handleLine(line);
  }

  if (result === null) {
    throw new ApiError(response.status, "unexpected_response", "The import ended without a session.");
  }
  return result;
}

/** `&delimiter=semicolon` for CSV only; the comma is the API default and XLSX has no separator. */
function delimiterQuery(format: ExportFormat, delimiter?: CsvDelimiter): string {
  return format === "csv" && delimiter === "semicolon" ? "&delimiter=semicolon" : "";
}

/** Paths that work without the workspace cookie, or are the ones that set it. */
const UNGATED_PATHS = /^\/(config|workspace|events|samples)(?=[/?]|$)/;

export function createApiClient(fetchImpl: Fetch = (...args) => fetch(...args), baseUrl = ""): ApiClient & AssistantApiClient & ComparisonApiClient & MemoryApiClient & OutputFormatApiClient & PreferencesApiClient & SampleApiClient & StandardColumnsApiClient & StoreUpdateApiClient & SupplierMarkupApiClient & SupplierManagementApiClient & SuppliersApiClient & WorkspaceApiClient & CombinedExportApiClient & EventsApiClient & UsageApiClient & WarmUpApiClient {
  let requestGate: () => Promise<void> | void = () => {};
  /** Every request but the warm-up goes through here, so a connection failure is always `network_error`. */
  async function send(path: string, init?: RequestInit): Promise<Response> {
    if (!UNGATED_PATHS.test(path)) {
      const waiting = requestGate();
      if (waiting) await waiting;
    }
    try {
      return await fetchImpl(`${baseUrl}${path}`, init);
    } catch {
      throw new ApiError(0, "network_error", "The Pricor server cannot be reached.");
    }
  }

  async function call<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await send(path, init);
    if (!response.ok) await fail(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  const json = (method: string, body: unknown): RequestInit => ({
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  /** A file the server makes for a request, with the name it gives it. */
  async function download(path: string, init: RequestInit, fallbackName: string): Promise<{ blob: Blob; fileName: string }> {
    const response = await send(path, init);
    if (!response.ok) await fail(response);
    const named = /filename="?([^";]+)"?/.exec(response.headers.get("Content-Disposition") ?? "");
    return { blob: await response.blob(), fileName: named?.[1] ?? fallbackName };
  }

  const base = (id: string) => `/imports/${encodeURIComponent(id)}`;
  const comparedProduct = (id: string) => `/compared-products/${encodeURIComponent(id)}`;

  return {
    listSheets: async (file) => {
      const form = new FormData();
      form.set("file", file);
      const data = await call<{ sheets: string[] }>("/sheets", { method: "POST", body: form });
      return data.sheets;
    },
    createImport(input) {
      return call("/imports", { method: "POST", body: buildImportForm(input) });
    },
    async createImportWithProgress(input, onStage) {
      const response = await send("/imports", {
        method: "POST",
        body: buildImportForm(input),
        headers: { Accept: "application/x-ndjson" },
      });
      if (!response.ok) await fail(response);
      const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
      if (!contentType.includes("application/x-ndjson")) {
        return (await response.json()) as SessionState;
      }
      return readImportStream(response, onStage);
    },
    getImport: (id) => call(base(id)),
    chooseHeader: (id, rowIndex) => call(`${base(id)}/header`, json("PUT", { row_index: rowIndex })),
    setRoles: (id, roles) => call(`${base(id)}/roles`, json("PUT", { roles })),
    answer: (id, questionId, option, confirmed = false) =>
      call(`${base(id)}/answers`, json("POST", { question_id: questionId, option, ...(confirmed && { confirmed }) })),
    setManualRate: (id, rate) => call(`${base(id)}/fx`, json("PUT", { rate })),
    refreshRate: (id) => call(`${base(id)}/fx/refresh`, { method: "POST" }),
    preview: (id, offset, limit, filter, rowNumber) => {
      const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
      const query = filter?.query?.trim();
      if (query) params.set("q", query);
      if (filter?.status && filter.status !== "all") params.set("status", filter.status);
      if (rowNumber != null) params.set("row_number", String(rowNumber));
      return call(`${base(id)}/preview?${params.toString()}`);
    },
    getRowContext: (id, rowNumber, radius = 2) =>
      call<RowContext>(`${base(id)}/rows/${rowNumber}/context?radius=${radius}`),
    resolveRows: (id, input) =>
      call<ResolveRowsResult>(`${base(id)}/resolve-rows`, json("POST", input)),
    approve: (id) => call(`${base(id)}/approve`, { method: "POST" }),
    report: (id, threshold) =>
      call(`${base(id)}/report${threshold === undefined ? "" : `?threshold=${encodeURIComponent(threshold)}`}`),
    activity: () => call("/activity"),
    cheapestChanges: (id) => call(`${base(id)}/cheapest-changes`),
    recentCheapestChanges: () => call("/compared-products/changes"),
    getSample: (id, limit = 5) => call(`${base(id)}/sample?limit=${limit}`),
    outputPreview: (id, limit) => call(`${base(id)}/output-preview?limit=${limit}`),
    async getOutputFormat() {
      try {
        return await call<OutputFormat>("/output-format");
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404) return null;
        throw failure;
      }
    },
    uploadOutputFormat(file) {
      const form = new FormData();
      form.set("file", file);
      return call<OutputFormat>("/output-format", { method: "POST", body: form });
    },
    confirmOutputFormat: (sources) => call<OutputFormat>("/output-format/mapping", json("PUT", { sources })),
    defineOutputFormat: (columns) => call<OutputFormat>("/output-format", json("PUT", { columns })),
    deleteOutputFormat: () => call<void>("/output-format", { method: "DELETE" }),
    setOutputPricing: (pricing) => call<OutputFormat>("/output-format/pricing", json("PUT", pricing)),
    setOutputStyle: (fileStyle) => call<OutputFormat>("/output-format/style", json("PUT", { file_style: fileStyle })),
    askQuestion: (id, questionId, message, history) =>
      call<AskReply>(`${base(id)}/questions/${encodeURIComponent(questionId)}/ask`, json("POST", { message, history })),
    askAssistant: createAskAssistant(call),
    async exportSheet(id, file, limit = 10) {
      const response = await send(`${base(id)}/${file === "products" ? "export" : "rejected"}?format=csv`);
      if (!response.ok) await fail(response);
      const [header = [], ...rows] = parseCsv(await response.text());
      return { header, rows: rows.slice(0, limit), total: rows.length };
    },
    exportUrl: (id, format, delimiter) => `${baseUrl}${base(id)}/export?format=${format}${delimiterQuery(format, delimiter)}`,
    rejectedUrl: (id, format, delimiter) => `${baseUrl}${base(id)}/rejected?format=${format}${delimiterQuery(format, delimiter)}`,
    reportUrl: (id, threshold, format = "csv", delimiter) =>
      `${baseUrl}${base(id)}/report/export?format=${format}${threshold === undefined ? "" : `&threshold=${encodeURIComponent(threshold)}`}${delimiterQuery(format, delimiter)}`,
    listMemories: () => call("/memories"),
    createMemoryNote: (text, supplierName) =>
      call("/memories", json("POST", { text, ...(supplierName?.trim() ? { supplier_name: supplierName.trim() } : {}) })),
    rememberSuggestion: (sessionId, questionId) =>
      call("/memories", json("POST", { session_id: sessionId, question_id: questionId })),
    editMemory: (id, text) => call(`/memories/${encodeURIComponent(id)}`, json("PATCH", { text })),
    deleteMemory: (id) => call(`/memories/${encodeURIComponent(id)}`, { method: "DELETE" }),
    config: () => call<ServerConfig>("/config"),
    usage: (credential) =>
      call<{ days: DailyTotals }>("/usage", { headers: { Authorization: `Bearer ${credential}` } }),
    workspace: () => call<WorkspaceInfo>("/workspace"),
    async currentWorkspace() {
      try {
        return await call<WorkspaceInfo>("/workspace/current");
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404 && failure.code === "workspace_not_found") return null;
        throw failure;
      }
    },
    setRequestGate: (gate) => { requestGate = gate; },
    claimWorkspace: (token) => call<WorkspaceInfo>("/workspace/claim", json("POST", { token })),
    googleSignIn: (credential, resolution = "auto", password, termsVersion) =>
      call<GoogleWorkspaceReply>(
        "/workspace/google",
        json("POST", {
          credential,
          resolution,
          ...(password !== undefined ? { password } : {}),
          ...(termsVersion !== undefined ? { terms_version: termsVersion } : {}),
        }),
      ),
    unlinkGoogleAccount: () => call<WorkspaceInfo>("/workspace/google", { method: "DELETE" }),
    signUp: (email, password, termsVersion) =>
      call<AuthWorkspaceReply>("/workspace/sign-up", json("POST", { email, password, terms_version: termsVersion })),
    signIn: (email, password, resolution = "auto") =>
      call<AuthWorkspaceReply>(
        "/workspace/sign-in",
        json("POST", { email, password, resolution }),
      ),
    signOut: () => call<{ status: "signed_out" }>("/workspace/sign-out", json("POST", {})),
    setPassword: (token, newPassword, proof) =>
      call<WorkspaceInfo>("/workspace/password", json("POST", { token, new_password: newPassword, ...proof })),
    linkGoogle: (token, credential, password) =>
      call<WorkspaceInfo>("/workspace/google/link", json("POST", { token, credential, password })),
    deleteWorkspace: (token, proof = {}) =>
      call<{ status: "deleted" }>("/workspace/delete", json("POST", { token, ...proof })),
    requestPasswordReset: (email) =>
      call<{ status: "sent" }>("/workspace/password-reset", json("POST", { email })),
    confirmPasswordReset: (token, password) =>
      call<{ status: "reset" }>(
        "/workspace/password-reset/confirm",
        json("POST", { token, password }),
      ),
    downloadCombined: (sessionIds, format, kind, delimiter) =>
      download(
        "/imports/combined-export",
        json("POST", { session_ids: sessionIds, format, kind, ...(format === "csv" && delimiter === "semicolon" ? { delimiter } : {}) }),
        `pricor-combined-${kind}.${format}`,
      ),
    recordEvent: (event, group) => call<void>("/events", json("POST", { event, group })),
    warmUp: () => requestWarmUp(fetchImpl, baseUrl),
    listSamples: () => call<SampleListing[]>("/samples"),
    listSuppliers: async () => {
      const data = await call<{ suppliers: string[] }>("/suppliers");
      return data.suppliers;
    },
    matchStore: (id, file) => {
      const form = new FormData();
      form.set("file", file);
      return call<StoreReview>(`${base(id)}/store-match`, { method: "POST", body: form });
    },
    linkStoreItems: async (id, supplierCode, items) => {
      const body = { supplier_code: supplierCode, items: items.map(({ url_id, variant }) => ({ url_id, variant })) };
      await call<unknown>(`${base(id)}/store-links`, json("PUT", body));
    },
    updateStore: (id, file, prices) => {
      const form = new FormData();
      form.set("file", file);
      form.set("prices", JSON.stringify(prices));
      return download(`${base(id)}/store-update`, { method: "POST", body: form }, "pricor-tiendanube.csv");
    },
    getPreferences: () => call<{ csv_delimiter: CsvDelimiter | null }>("/preferences"),
    setPreferences: (preferences) => call<{ csv_delimiter: CsvDelimiter | null }>("/preferences", json("PUT", preferences)),
    getStandardColumns: () => call<StandardColumns>("/output-format/standard-columns"),
    chooseStandardColumns: (columns) => call<StandardColumns>("/output-format/standard-columns", json("PUT", { columns })),
    resetStandardColumns: () => call<void>("/output-format/standard-columns", { method: "DELETE" }),
    getSupplierMarkup: (supplier) => call<SupplierMarkup>(`/suppliers/markup?supplier=${encodeURIComponent(supplier)}`),
    setSupplierMarkup: (supplier, markup) =>
      call<SupplierMarkup>("/suppliers/markup", json("PUT", { supplier, markup_percent: markup })),
    listSupplierDetails: () => call<SuppliersOverview>("/suppliers/details"),
    renameSupplier: (supplier, newName) =>
      call<SupplierSummary>("/suppliers/rename", json("POST", { supplier, new_name: newName })),
    mergeSuppliers: (source, target) =>
      call<SupplierMergeResult>("/suppliers/merge", json("POST", { source, target })),
    deleteSupplier: (supplier) =>
      call<void>(`/suppliers?supplier=${encodeURIComponent(supplier)}`, { method: "DELETE" }),
    compareProducts: (rate) =>
      call<ComparisonTable>(rate ? `/compared-products?${new URLSearchParams(rate).toString()}` : "/compared-products"),
    searchProducts: (text, supplier) =>
      call<ProductMatches>(`/compared-products/search?${new URLSearchParams(supplier ? { q: text, supplier } : { q: text }).toString()}`),
    suggestCandidates: (supplier, supplierCode) =>
      call<ProductCandidates>(`/compared-products/candidates?${new URLSearchParams({ supplier, supplier_code: supplierCode }).toString()}`),
    commentCandidates: (supplier, supplierCode) =>
      call<CandidateComments>("/compared-products/candidates/comments", json("POST", { supplier, supplier_code: supplierCode })),
    createComparedProduct: (name, presentations, seen) =>
      call<SavedComparedProduct>("/compared-products", json("POST", { name, presentations, seen })),
    renameComparedProduct: (id, name) =>
      call<SavedComparedProduct>(comparedProduct(id), json("PATCH", { name })),
    deleteComparedProduct: (id) => call<void>(comparedProduct(id), { method: "DELETE" }),
    setPresentation: (id, presentation) =>
      call<SavedComparedProduct>(`${comparedProduct(id)}/presentation`, json("PUT", presentation)),
    removePresentation: (id, supplier) =>
      call<SavedComparedProduct>(`${comparedProduct(id)}/presentation?supplier=${encodeURIComponent(supplier)}`, {
        method: "DELETE",
      }),
    async downloadSample(sample) {
      const response = await send(`/samples/${encodeURIComponent(sample.id)}`);
      if (!response.ok) await fail(response);
      const bytes = await response.arrayBuffer();
      return new File([bytes], sample.file_name, { type: response.headers.get("Content-Type") ?? "" });
    },
  };
}
