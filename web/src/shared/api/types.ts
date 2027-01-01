/** Shapes returned by the Pricor API (see src/pricor/entrypoints/api.py). */

export type Language = "en" | "es";

/** A synthetic sample price list shipped with the server (`GET /samples`). */
export interface SampleListing {
  id: string;
  file_name: string;
  supplier_name: string;
  week: number;
  title: Record<Language, string>;
  description: Record<Language, string>;
}

/** What `POST /events` records about a tester's group: it arrived, loaded a list, approved, downloaded. */
export type SignsEvent = "signs_visit" | "signs_list_loaded" | "signs_printed";
export type FunnelEvent = "landing_visit" | "visit" | "import_started" | "approved" | "downloaded" | SignsEvent;

/** What the server accepts for an upload; the supported-files page shows these instead of copies. */
export interface UploadLimits {
  extensions: string[];
  max_upload_bytes: number;
  /** Rows per sheet, shared by spreadsheets and PDFs. */
  max_rows: number;
  /** Pages a scanned PDF may have, since it is read page by page with a vision model. */
  max_vision_pages: number;
}

export interface ServerConfig {
  model_provider: "ollama" | "gemini" | "openrouter";
  demo: boolean;
  /** True when each visitor gets a private workspace (`GET /workspace`). */
  workspaces?: boolean;
  google_client_id?: string;
  upload_limits?: UploadLimits;
}

export interface WorkspaceAccount {
  email: string;
  /** How its owner can confirm who they are; only in the answers about the workspace, not in those of a sign-in. */
  sign_in_methods?: ("password" | "google")[];
}

export type GoogleResolution = "auto" | "use_account" | "link_current";

export interface WorkspaceInfo {
  link: string;
  account?: WorkspaceAccount | null;
}

export interface GoogleWorkspaceReply {
  /** `terms_required`: this would be a new account, and it did not come with the current terms accepted. */
  status: "linked" | "switched" | "conflict" | "password_required" | "terms_required";
  link?: string;
  account?: WorkspaceAccount | null;
}

export interface AuthWorkspaceReply {
  status: "linked" | "switched" | "conflict";
  link: string;
  account: WorkspaceAccount;
}

export type SessionStatus =
  | "header_choice_required"
  | "role_confirmation_required"
  | "questions_pending"
  | "fx_rate_required"
  | "ready_for_preview"
  | "approved";

export type ColumnRole =
  | "code"
  | "description"
  | "cost_price"
  | "unit_price"
  | "retail_price"
  | "vat_rate"
  | "units_per_pack"
  | "barcode"
  | "discount"
  | "currency"
  | "ignore";

export const COLUMN_ROLES: readonly ColumnRole[] = [
  "code",
  "description",
  "cost_price",
  "unit_price",
  "retail_price",
  "vat_rate",
  "units_per_pack",
  "barcode",
  "discount",
  "currency",
  "ignore",
];

export interface HeaderCandidate {
  row_index: number;
  file_row: number;
  cells: string[];
}

export interface HeaderState {
  row_index: number | null;
  confidence: number;
  ambiguous: boolean;
  candidates: HeaderCandidate[];
}

export interface StageProposal {
  stage: string;
  role: ColumnRole;
  score: number;
  rationale: string;
}

export interface ColumnState {
  index: number;
  header: string;
  role: ColumnRole | null;
  /** A cascade stage name ("heuristics", "gemma"), "user", "saved_plan", or null while undecided. */
  decided_by: string | null;
  score: number;
  rationale: string;
  /** A few representative cell values from the column. */
  samples: string[];
  /** Most values are conditional quantity discounts ("10% x 10 UN"), which cannot lower a unit cost. */
  quantity_discount?: boolean;
  /** Data rows with an empty cell in this column, out of `data_rows`. */
  empty_rows?: number;
  data_rows?: number;
  proposals: StageProposal[];
}

export interface LocalizedText {
  en: string;
  es: string;
}

export interface QuestionOption {
  token: string;
  label: LocalizedText;
  /** Only on questions with a long list: "primary" options are buttons, "more" ones go in a select. */
  group?: "primary" | "more";
}

export interface Suggestion {
  suggested_by: string;
  option: string;
  confidence: number;
  calibrated: boolean;
  evidence: { column_index: number; sample: string }[];
  /** Memories the advisor used; older servers omit this field. */
  memory_ids?: string[];
  /** True when the suggestion rests on the note the user typed with the file; older servers omit it. */
  cites_note?: boolean;
}

export type MemorySource = "user_note" | "accepted_suggestion";

export interface Memory {
  id: string;
  text: string;
  supplier_name: string | null;
  source: MemorySource;
  created_at: string;
  updated_at: string;
}

/** A template column's source: `field:<name>`, `empty` or `constant:<text>`. */
export type OutputSource = string;

/** How a column's cell is written; mirrors the server's `OUTPUT_KINDS`. */
export type OutputKind = "text" | "description" | "code" | "number" | "price";

export interface OutputFormatColumn {
  index: number;
  name: string;
  samples: string[];
  proposal: { source: OutputSource; proposed_by: "gemma" | "heuristics" | "user"; confidence: number };
  /** The confirmed source; null while the format is only proposed. */
  source: OutputSource | null;
  /** How the cell is written; null or absent for a format saved before types existed. */
  kind?: OutputKind | null;
}

/** How well a template looks like a products file, decided by the proposed mappings. */
export interface OutputFormatFit {
  matched: number;
  total: number;
  unmatched: string[];
  mismatch: boolean;
}

/** The step a selling price is rounded UP to; null keeps two decimals. */
export type RoundUpStep = 1 | 10 | 50 | 100;

/** The store-wide markup on net cost behind the optional selling-price column. */
export interface OutputPricing {
  /** Exact decimal text such as "30.5"; null while no markup is set. */
  markup_percent: string | null;
  round_up_to: RoundUpStep | null;
  /** The VAT rate of products whose list gives none, such as "21"; null while VAT is not added. */
  vat_percent: string | null;
}

/** A standard column that a list brings, whether or not the store writes it. */
export interface PreviewColumn {
  field: string;
  name: string;
  standard_name: string;
  visible: boolean;
}

/** One column of the choice; a null name asks for the standard one. */
export interface ColumnChoice {
  field: string;
  visible: boolean;
  name: string | null;
}

/** What the store changed about the standard columns (`/output-format/standard-columns`). */
export interface StandardColumns {
  customized: boolean;
  hidden: string[];
  names: Record<string, string>;
}

/** The markup of one supplier (`/suppliers/markup`); null `markup_percent` means the store-wide one applies. */
export interface SupplierMarkup {
  supplier: string;
  markup_percent: string | null;
  store_markup_percent: string | null;
}

export interface SupplierNote {
  id: string;
  text: string;
  source: MemorySource;
  created_at: string;
  updated_at: string;
}

export interface SupplierSummary {
  name: string;
  last_import_at: string | null;
  import_count: number;
  plan_versions: number;
  markup_percent: string | null;
  store_links_count: number;
  sessions_count: number;
  compared_products_count: number;
  notes: SupplierNote[];
}

/** The supplier that is left, and in how many compared products its own presentation stayed. */
export interface SupplierMergeResult extends SupplierSummary {
  compared_products_kept: number;
}

export interface SuppliersOverview {
  store_markup_percent: string | null;
  suppliers: SupplierSummary[];
}

/**
 * The store-wide layout of the products file: a template the user uploaded, columns the user
 * defined by hand, or both. `name` is the template file name, or empty for a hand-made list.
 */
export interface OutputFormat {
  name: string;
  state: "proposed" | "confirmed";
  fields: string[];
  columns: OutputFormatColumn[];
  fit?: OutputFormatFit;
  /** Absent only in fixtures that predate pricing; the server always sends it. */
  pricing?: OutputPricing;
  /** The source of the computed selling price; it is not in `fields` and needs a markup. */
  selling_price_source?: string;
  /** Absent only in fixtures that predate styling; the server always sends it. */
  file_style?: FileStyle;
  /** A style was captured from an .xlsx/.xlsm template, even while the format is still proposed. */
  template_has_style?: boolean;
  /** The template style can be used now: captured, confirmed and at least one template column. */
  template_style_available?: boolean;
}

/** The look of the XLSX file: Pricor's own, or the one copied from the user's template. */
export type FileStyle = "standard" | "template";

/** One column of a hand-edited output format; `template_index` links it to a template column. */
export interface OutputColumnDefinition {
  name: string;
  source: OutputSource;
  template_index: number | null;
  kind: OutputKind;
}

/** One turn of the side conversation about a question. */
export interface AskTurn {
  role: "user" | "model";
  text: string;
}

/** Gemma's answer about a question; `suggested_option` is one of its option tokens, never applied. */
export interface AskReply {
  reply: string;
  suggested_option: string | null;
}

export type {
  AskAssistantInput,
  AssistantCitation,
  AssistantCitationKind,
  AssistantReply,
  AssistantRowStatus,
  AssistantScreen,
} from "./assistant";

export interface NoteConflict {
  note_option: string;
  file_option: string | null;
  file_evidence: { column_index: number; sample: string }[];
}

/** One currency was chosen for the whole list, but the file marks some rows in another one. */
export interface CurrencyMismatch {
  chosen: string;
  rows: number;
  total_rows: number;
  /** The other currencies, the most frequent first. */
  found: string[];
  /** False while the choice waits for the user's confirmation. */
  confirmed: boolean;
}

export interface Question {
  id: string;
  text: LocalizedText;
  options: QuestionOption[];
  allows_custom: boolean;
  reason: string;
  model_phrasing: string | null;
  suggestion: Suggestion | null;
  note_conflict?: NoteConflict | null;
}

export interface Notice {
  code: string;
  message: string;
  stage: string | null;
}

export type PlanChangeKind =
  | "moved"
  | "retyped"
  | "new"
  | "missing"
  | "sheet_changed"
  | "header_row_changed";

/** One difference between a new file and the saved plan it reuses. */
export interface PlanChange {
  kind: PlanChangeKind;
  /** Normalized column header; empty for sheet and header-row changes. */
  header: string;
  old_index: number | null;
  new_index: number | null;
  old_type: string | null;
  new_type: string | null;
  /** For a missing column: the saved plan read it. */
  used_by_plan: boolean;
  /** What the saved plan used the column for. */
  role: string | null;
  old_value: string | null;
  new_value: string | null;
}

/** The exchange rate one run converts with (see `FxSnapshot` on the server). */
export interface FxSnapshot {
  /** Exact decimal text. */
  rate: string;
  /** The plan's rate type, or "manual" for a rate the user typed. */
  rate_type: string;
  side: "compra" | "venta";
  /** "dolarapi" or "manual". */
  source: string;
  quoted_at: string;
  /** ISO date of the quote. */
  date: string;
  /** A cached quote used because the live source could not be reached. */
  stale: boolean;
}

/** `null` on a session whose plan does not convert currency. */
export interface FxState {
  from: string;
  to: string;
  rate_type: string;
  side: "compra" | "venta";
  /** Why no live rate could be obtained, when `snapshot` is null. */
  error: string | null;
  snapshot: FxSnapshot | null;
}

export type ComparisonUnit = "piece" | "m" | "cm" | "mm" | "m2" | "kg" | "g" | "l" | "ml";

/** What the store buys from one supplier, as the user confirmed it. */
export interface Presentation {
  supplier: string;
  supplier_code: string;
  description: string;
  /** How much the saved cost covers, in `unit`: decimal text. */
  quantity: string;
  unit: ComparisonUnit;
  /** Not the same product, but the user accepts it instead. */
  equivalent: boolean;
}

/** A product the user compares, as saved (`/compared-products`). */
export interface SavedComparedProduct {
  id: string;
  name: string;
  presentations: Presentation[];
}

/** The row of an approved list that a cost comes from, with the supplier's own values. */
export interface ComparedCost {
  import_id: string;
  /** Null when the import's session is gone. */
  file_name: string | null;
  row_number: number;
  listed_at: string;
  description: string;
  unit_cost_net: string;
  currency: string;
}

/** A row of a latest approved list that can be compared. */
export interface FoundProduct {
  supplier: string;
  supplier_code: string;
  cost: ComparedCost;
  /** What the cost covers as far as the row says it, for the user to confirm. */
  proposed: { quantity: string; unit: ComparisonUnit } | null;
}

export interface ProductMatch extends FoundProduct {
  /** Other rows of the list have this code, so it does not name one product. */
  repeated_code: boolean;
}

export interface ProductMatches {
  /** How many rows match, also those left out of `products`. */
  total: number;
  products: ProductMatch[];
}

/** A row of another supplier that may be the same product. Only the user decides it. */
export interface ProductCandidate extends FoundProduct {
  reasons: ("barcode" | "text")[];
  /** Sizes and pack counts that only one of the two descriptions has. */
  differences: { product: string[]; candidate: string[] };
}

export interface ProductCandidates {
  /** The same while these are the rows. Sent back when a pair is confirmed (`SeenCandidates`). */
  version: string;
  product: FoundProduct;
  candidates: ProductCandidate[];
}

/** The candidates on screen when a pair was confirmed: with other ones now, nothing is saved. */
export interface SeenCandidates {
  supplier: string;
  supplier_code: string;
  version: string;
}

/** Rows that may be a product the user asked the assistant about and does not compare yet. */
export interface MatchProposal extends ProductMatches {
  query: string;
}

/** A detail that a model says is different, with what each description states. A suggestion only. */
export interface CandidateDifference {
  kind: "brand" | "model" | "colour" | "size" | "pack";
  product: string;
  candidate: string;
}

export interface CandidateComment {
  import_id: string;
  row_number: number;
  differences: CandidateDifference[];
}

export interface CandidateComments {
  /** Only of the candidates with something to say. */
  comments: CandidateComment[];
}

/** Why a supplier cannot be the cheapest. */
export type ComparisonBlocker =
  | "missing_from_latest_list"
  | "ambiguous_code"
  | "to_review"
  | "zero_cost"
  | "no_exchange_rate"
  | "units_not_convertible";

export interface ComparedLine {
  presentation: Presentation;
  cost: ComparedCost | null;
  /** The rows of an `ambiguous_code`. */
  repeated_rows: number[];
  /** Per base unit, in the supplier's `currency`. */
  unit_cost: string | null;
  currency: string | null;
  /** `unit_cost` in the currency of the comparison. */
  comparable_cost: string | null;
  /** Over 30 days: it warns, and the supplier still counts. */
  old_list: boolean;
  blockers: ComparisonBlocker[];
}

export interface ComparedProduct {
  id: string;
  name: string;
  currency: string;
  unit: ComparisonUnit | null;
  /** Several in a tie, none when there is no cheapest. */
  cheapest: string[];
  tie: boolean;
  /** How much less the only cheapest costs than the next one: "1.7" or "<0.1". */
  saving_percent: string | null;
  suppliers: ComparedLine[];
}

/** The one rate that converts the whole table. */
export interface ComparisonRate {
  from: string;
  to: string;
  rate_type: string;
  side: "compra" | "venta";
  error: string | null;
  snapshot: FxSnapshot | null;
}

/** A market rate, or one the user typed. */
export type ComparisonRateChoice = { rate_type: string; side: "compra" | "venta" } | { rate: string };

export interface ComparisonTable {
  /** Null when no cost needs it. */
  exchange_rate: ComparisonRate | null;
  products: ComparedProduct[];
}

/** A compared product whose cheapest supplier was changed by one list. */
export interface CheapestChange {
  import_id: string;
  /** The supplier of that list. */
  supplier: string;
  listed_at: string;
  /** Who was the cheapest without the list: several in a tie, none when nobody was. */
  previous_cheapest: string[];
  /** Who was the cheapest and can no longer be compared, when that is why it changed. */
  lost: { supplier: string; blockers: ComparisonBlocker[] } | null;
  /** The comparison with the list. */
  product: ComparedProduct;
}

export interface CheapestChanges {
  exchange_rate: ComparisonRate | null;
  changes: CheapestChange[];
}

export type ImportMode = "first_import" | "reuse";

export interface SessionState {
  id: string;
  status: SessionStatus;
  supplier_name: string;
  file_name: string;
  sheet_name: string;
  header: HeaderState;
  columns: ColumnState[];
  role_issues: string[];
  questions: Question[];
  answers: Record<string, string>;
  /** The question behind each answer, also the ones this browser never asked; older servers omit it. */
  answered_questions?: Question[];
  /** Ids of the answers that came from the supplier's previous list; older servers omit it. */
  reused_answers?: string[];
  /** Older servers omit it. */
  currency_mismatch?: CurrencyMismatch | null;
  notices: Notice[];
  approved: boolean;
  mode: ImportMode;
  based_on_plan_version: number | null;
  based_on_approved_at?: string | null;
  changes: PlanChange[];
  fx: FxState | null;
  /** The one-time note given with the file; older servers omit it. */
  note?: string | null;
}

export interface TraceStep {
  step: string;
  value: string;
  /** On `convert_currency` only: the unrounded amount that was converted, and the rate it was multiplied by. */
  source?: string;
  rate?: string;
}

export interface PreviewItem {
  row_number: number;
  status: "accepted" | "rejected";
  original: string[];
  trace: TraceStep[];
  record: Record<string, string | null> | null;
  reasons: string[];
}

export interface PreviewTotals {
  data_rows: number;
  accepted: number;
  rejected: number;
  rejected_rows: { row_number: number; reasons: string[] }[];
  reason_counts: Record<string, number>;
  skipped_rows: Record<string, number>;
}

export type PreviewStatusFilter = "all" | "accepted" | "rejected";

export interface PreviewFilter {
  query: string;
  status: PreviewStatusFilter;
}

export interface PreviewPage {
  offset: number;
  limit: number;
  total_items: number;
  totals: PreviewTotals;
  items: PreviewItem[];
}

export interface RowContextEntry {
  row_number: number;
  row_class: string;
  cells: string[];
  is_target: boolean;
  ignored: boolean;
}

export interface RowContext {
  row_number: number;
  headers: string[];
  column_indexes?: number[];
  target_columns: number[];
  rows: RowContextEntry[];
}

export type ResolveRowsAction =
  | "ignore_row"
  | "ignore_by_reason"
  | "edit_cell"
  | "edit_by_reason"
  | "restore_ignored";

export interface ResolveRowsInput {
  action: ResolveRowsAction;
  row_number?: number;
  reason?: string;
  column_index?: number;
  value?: string;
}

export interface ResolveRowsResult {
  affected: number;
  ignored_count: number;
  override_count: number;
  totals: PreviewTotals;
}

export type ExportFormat = "csv" | "xlsx";

export type ImportProgressStage = "reading" | "profiling" | "classifying" | "building_plan";

export const IMPORT_PROGRESS_STAGES: readonly ImportProgressStage[] = [
  "reading",
  "profiling",
  "classifying",
  "building_plan",
];

export interface CreateImportInput {
  file: File;
  supplierName: string;
  sheet?: string;
  language: Language;
  /** Ignore the supplier's saved plan and run a first import. */
  forceFirstImport?: boolean;
  /** Context for the model about this file only; sent when it is not blank. */
  note?: string;
  /** Skip the "does this look like a price list" check after the user confirmed it is one. */
  continueAnyway?: boolean;
}

/** What the server detected when it stopped a file that does not look like a price list. */
export interface NotAPriceListDetails {
  verdict?: "unsure" | "not_price_list";
  reasons?: string[];
}

export interface ReportChange {
  supplier_code: string;
  description: string;
  currency: string;
  previous_cost: string;
  current_cost: string;
  change: string;
  /** Percentage rounded for display ("4.20"), or null when the previous cost was zero. */
  change_pct: string | null;
  anomaly: boolean;
}

export interface ReportProduct {
  supplier_code: string;
  description: string;
  currency: string;
  unit_cost_net: string;
}

export interface ReportCurrencyChange {
  supplier_code: string;
  description: string;
  previous_currency: string;
  current_currency: string;
  previous_cost: string;
  current_cost: string;
}

export interface ReportAmbiguousCode {
  supplier_code: string;
  previous_count: number;
  current_count: number;
}

export interface ReportImport {
  import_id: string;
  imported_at: string;
  record_count: number;
}

export interface ReportSummary {
  unchanged: number;
  increases: number;
  decreases: number;
  from_zero: number;
  new_products: number;
  discontinued: number;
  currency_changed: number;
  ambiguous: number;
  anomalies: number;
  /** Median change of the increases and decreases, as a rounded percentage ("4.20"). */
  median_change_pct: string | null;
}

/** What changed between an approved import and the supplier's previous approved one. */
export interface PriceReport {
  import_id: string;
  supplier_name: string;
  /** The anomaly threshold as a ratio ("0.30" is 30%). */
  threshold: string;
  previous_import: ReportImport;
  current_import: ReportImport;
  summary: ReportSummary;
  increases: ReportChange[];
  decreases: ReportChange[];
  from_zero: ReportChange[];
  anomalies: ReportChange[];
  new_products: ReportProduct[];
  discontinued: ReportProduct[];
  currency_changed: ReportCurrencyChange[];
  ambiguous_codes: ReportAmbiguousCode[];
}

/** One of the biggest price rises of an approved import (`GET /activity`). */
export interface ActivityIncrease {
  supplier_code: string;
  description: string;
  previous_cost: string;
  current_cost: string;
  /** Percentage rounded for display ("4.20"), or null when the previous cost was zero. */
  change_pct: string | null;
}

export interface ActivityChanges {
  increases: number;
  decreases: number;
  new_products: number;
  discontinued: number;
  /** Up to 5, biggest rise first. */
  top_increases: ActivityIncrease[];
}

export interface ActivityPreviousImport {
  import_id: string;
  approved_at: string;
  product_count: number;
}

export interface ActivityImport {
  import_id: string;
  supplier_name: string;
  /** ISO date-time of the approval. */
  approved_at: string;
  product_count: number;
  /** Null for a supplier's first approved import; then `changes` is null too. */
  previous_import: ActivityPreviousImport | null;
  changes: ActivityChanges | null;
}

export interface ActivitySupplier {
  supplier_name: string;
  last_approved_at: string;
}

/** Approved imports (newest first) and each supplier's last approved list. */
export interface Activity {
  imports: ActivityImport[];
  suppliers: ActivitySupplier[];
}

/** A row of the signed list, as the store review shows it. */
export interface StoreListRow {
  row_number: number;
  supplier_code: string;
  description: string;
  barcode: string | null;
  unit_cost_net: string;
  currency: string;
}

/** A product of the store, or one variant of it. */
export interface StoreItem {
  row_number: number;
  url_id: string;
  name: string;
  variant: Array<{ property: string; value: string }>;
  sku: string;
  barcode: string;
  price: string | null;
  promotional_price: string | null;
  cost: string | null;
}

export type StorePriceStatus = "up" | "down" | "same" | "new" | "no_price";

export interface StoreMatchedPair {
  row: StoreListRow;
  item: StoreItem;
  /** "link" when the user paired them by hand. */
  matched_by: Array<"link" | "sku" | "barcode">;
  barcode_differs: boolean;
  status: StorePriceStatus;
  new_price: string | null;
  /** The cost a promotional price is compared with: in pesos, with VAT when prices carry it. */
  cost: string | null;
  change_pct: string | null;
  large_change: boolean;
  promotion: "active" | "not_below_price" | "below_cost" | null;
  no_price_reason: "no_markup" | "other_currency" | "no_cost" | null;
}

export interface StoreUnmatchedRow {
  row: StoreListRow;
  reason: "not_in_store" | "several_store_items" | "several_supplier_rows" | "linked_to_another_code" | "link_not_in_store";
  candidates: StoreItem[];
}

export interface StoreUnmatchedItem {
  item: StoreItem;
  reason: "no_code" | "no_supplier_row" | "ambiguous" | "linked_code_not_in_list";
}

/** What tells one product or variant from the others in the store. */
export type StoreItemId = Pick<StoreItem, "url_id" | "variant">;

export interface StorePricing {
  markup_percent: string | null;
  /** Null without a markup, or when the import was signed before this was recorded. */
  markup_from: "store" | "supplier" | null;
  round_up_to: number | null;
  vat_percent: string | null;
  /** Fixed when the import was signed; otherwise it is the pricing in force now. */
  frozen: boolean;
}

/** A signed list against the products of the store (`POST /imports/{id}/store-match`). */
export interface StoreReview {
  import_id: string;
  supplier_name: string;
  pricing: StorePricing;
  summary: Record<StorePriceStatus, number> & {
    matched: number;
    unmatched_rows: number;
    unmatched_items: number;
    large_changes: number;
    promotions: number;
    promotions_below_cost: number;
  };
  matched: StoreMatchedPair[];
  unmatched_rows: StoreUnmatchedRow[];
  unmatched_items: StoreUnmatchedItem[];
  /** Links of codes in this list to products that are no longer in the store. */
  missing_links: Array<StoreItemId & { supplier_code: string }>;
}

/** Everything the server counts; `account_created` is recorded only by the server. */
export type UsageEvent = FunnelEvent | "account_created";
/** Counts per event, per ISO day in Argentina. */
export type DailyTotals = Record<string, Partial<Record<UsageEvent, number>>>;
