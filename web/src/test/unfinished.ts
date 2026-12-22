import { vi } from "vitest";
import { ApiError, type ApiClient, type CombinedExportApiClient } from "../shared/api/client";
import type { UnfinishedImport } from "../shared/api/types";
import { previewPage } from "./fixtures";

/** A client with Home, pausing and resuming; every call a test does not set up fails loudly. */
export function unfinishedApi(overrides: Partial<ApiClient & CombinedExportApiClient> = {}): ApiClient & CombinedExportApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn(unexpected("createImport")),
    getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")),
    setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")),
    setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")),
    preview: vi.fn().mockResolvedValue(previewPage()),
    approve: vi.fn(unexpected("approve")),
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    report: vi.fn(() => Promise.reject(new ApiError(409, "no_previous_import", "nothing to compare with"))),
    exportUrl: () => "",
    rejectedUrl: () => "",
    reportUrl: () => "",
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
    downloadCombined: vi.fn(unexpected("downloadCombined")),
    activity: vi.fn().mockResolvedValue({ imports: [], suppliers: [] }),
    listUnfinishedImports: vi.fn().mockResolvedValue([]),
    discardImport: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

export function unfinished(overrides: Partial<UnfinishedImport> = {}): UnfinishedImport {
  return {
    id: "s1",
    supplier_name: "Ferreteria Ejemplo",
    file_name: "lista.csv",
    sheet_name: "lista",
    status: "questions_pending",
    mode: "first_import",
    updated_at: "2026-12-20T12:00:00Z",
    ...overrides,
  };
}
