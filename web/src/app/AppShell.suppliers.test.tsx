import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type {
  ApiClient,
  MemoryApiClient,
  SupplierManagementApiClient,
  SupplierMarkupApiClient,
  SuppliersApiClient,
} from "../shared/api/client";
import type { Activity, Memory, SuppliersOverview } from "../shared/api/types";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const initialOverview: SuppliersOverview = {
  store_markup_percent: "40",
  suppliers: [
    {
      name: "Acero Sur",
      last_import_at: "2026-12-05T10:00:00Z",
      import_count: 1,
      plan_versions: 1,
      markup_percent: null,
      store_links_count: 0,
      sessions_count: 1,
      compared_products_count: 0,
      notes: [],
    },
    {
      name: "Ferretería Norte",
      last_import_at: "2026-12-10T15:30:00Z",
      import_count: 2,
      plan_versions: 1,
      markup_percent: "35",
      store_links_count: 1,
      sessions_count: 1,
      compared_products_count: 0,
      notes: [
        {
          id: "m1",
          text: "Prices include VAT",
          source: "user_note",
          created_at: "2026-12-01T10:00:00Z",
          updated_at: "2026-12-01T10:00:00Z",
        },
      ],
    },
  ],
};

const sampleActivity: Activity = {
  imports: [
    {
      import_id: "imp-1",
      supplier_name: "Ferretería Norte",
      approved_at: "2026-12-10T15:30:00Z",
      product_count: 20,
      previous_import: null,
      changes: null,
    },
  ],
  suppliers: [{ supplier_name: "Ferretería Norte", last_approved_at: "2026-12-10T15:30:00Z" }],
};

const sampleMemory: Memory = {
  id: "m1",
  text: "Prices include VAT",
  supplier_name: "Ferretería Norte",
  source: "user_note",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

function makeShellApi(): ApiClient & MemoryApiClient & SuppliersApiClient & SupplierMarkupApiClient & SupplierManagementApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn(unexpected("createImport")),
    getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")),
    setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")),
    setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")),
    preview: vi.fn(unexpected("preview")),
    approve: vi.fn(unexpected("approve")),
    report: vi.fn(unexpected("report")),
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    exportUrl: () => "",
    rejectedUrl: () => "",
    reportUrl: () => "",
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
    activity: vi.fn().mockResolvedValue(sampleActivity),
    listMemories: vi.fn().mockResolvedValue([sampleMemory]),
    createMemoryNote: vi.fn().mockResolvedValue(sampleMemory),
    rememberSuggestion: vi.fn(unexpected("rememberSuggestion")),
    editMemory: vi.fn(unexpected("editMemory")),
    deleteMemory: vi.fn(unexpected("deleteMemory")),
    listSuppliers: vi.fn().mockResolvedValue(["Acero Sur", "Ferretería Norte"]),
    getSupplierMarkup: vi.fn(),
    setSupplierMarkup: vi.fn().mockResolvedValue({
      supplier: "Acero Sur",
      markup_percent: "30",
      store_markup_percent: "40",
    }),
    listSupplierDetails: vi.fn().mockResolvedValue(initialOverview),
    renameSupplier: vi.fn().mockResolvedValue({
      ...initialOverview.suppliers[0],
      name: "Acero del Sur",
    }),
    mergeSuppliers: vi.fn().mockResolvedValue({ ...initialOverview.suppliers[1], compared_products_kept: 0 }),
    deleteSupplier: vi.fn().mockResolvedValue(undefined),
  };
}

describe("AppShell suppliers view", () => {
  it("opens Suppliers from the Home card and refreshes saved suppliers and notes after delete", async () => {
    const api = makeShellApi();
    renderWithI18n(<AppShell api={api} />);

    // Open via Home's "Manage suppliers" link
    await userEvent.click(await screen.findByRole("button", { name: "Manage suppliers" }));
    const norteRow = await screen.findByRole("article", { name: "Ferretería Norte" });

    // Delete triggers refresh of savedSuppliers and memories
    await userEvent.click(within(norteRow).getByRole("button", { name: "Actions for Ferretería Norte" }));
    await userEvent.click(within(norteRow).getByRole("menuitem", { name: "Delete" }));
    await userEvent.click(within(norteRow).getByRole("button", { name: "Delete supplier" }));

    expect(api.deleteSupplier).toHaveBeenCalledWith("Ferretería Norte");
    expect(api.listSuppliers).toHaveBeenCalledTimes(2);
    expect(api.listMemories).toHaveBeenCalledTimes(2);
  });

  it("opens the Notes drawer pre-scoped to a supplier when clicking Add note", async () => {
    const api = makeShellApi();
    renderWithI18n(<AppShell api={api} />);

    await userEvent.click(screen.getByRole("button", { name: "Suppliers" }));
    const surRow = await screen.findByRole("article", { name: "Acero Sur" });

    await userEvent.click(within(surRow).getByRole("button", { name: "Actions for Acero Sur" }));
    await userEvent.click(within(surRow).getByRole("menuitem", { name: "Add note" }));
    expect(await screen.findByRole("radio", { name: "One supplier" })).toBeChecked();
    expect(screen.getByLabelText("Supplier")).toHaveValue("Acero Sur");
  });
});
