import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type OutputFormatApiClient } from "../shared/api/client";
import type { OutputFormat } from "../shared/api/types";
import { previewPage, session } from "../test/fixtures";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const ready = session({ status: "ready_for_preview", answers: { currency: "ARS" } });
const approved = { ...ready, status: "approved" as const, approved: true };

const confirmed: OutputFormat = {
  name: "mi-sistema.xlsx",
  state: "confirmed",
  fields: ["supplier_code", "unit_cost_net"],
  columns: [
    { index: 0, name: "Código", samples: [], proposal: { source: "field:supplier_code", proposed_by: "gemma", confidence: 0.9 }, source: "field:supplier_code", kind: "code" },
    { index: 1, name: "Costo", samples: [], proposal: { source: "field:unit_cost_net", proposed_by: "gemma", confidence: 0.9 }, source: "field:unit_cost_net", kind: "price" },
  ],
};

function fakeApi(stored: OutputFormat | null, overrides: Partial<ApiClient> = {}): ApiClient & OutputFormatApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn().mockResolvedValue(ready),
    getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")),
    setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")),
    setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")),
    preview: vi.fn().mockResolvedValue(previewPage()),
    approve: vi.fn().mockResolvedValue(approved),
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    report: vi.fn(() => Promise.reject(new ApiError(409, "no_previous_import", "nothing to compare with"))),
    exportUrl: (id, format) => `/imports/${id}/export?format=${format}`,
    rejectedUrl: (id, format) => `/imports/${id}/rejected?format=${format}`,
    reportUrl: (id) => `/imports/${id}/report/export?format=csv`,
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
    getOutputFormat: vi.fn().mockResolvedValue(stored),
    uploadOutputFormat: vi.fn(),
    confirmOutputFormat: vi.fn(),
    defineOutputFormat: vi.fn(),
    deleteOutputFormat: vi.fn(),
    setOutputPricing: vi.fn(),
    setOutputStyle: vi.fn(),
    ...overrides,
  };
}

async function toPreview() {
  await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a,b"], "lista.csv"));
  await userEvent.clear(screen.getByLabelText("Supplier for lista.csv"));
  await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Ferreteria Ejemplo");
  await userEvent.click(screen.getByRole("button", { name: "Start import" }));
}

const stageNames = () => within(screen.getByRole("navigation", { name: /^Step \d of 3$/ })).getAllByRole("listitem").map((item) => item.textContent);

describe("output format view", () => {
  it("keeps the progress to 3 stages without an extra Output format stop", async () => {
    renderWithI18n(<AppShell api={fakeApi(confirmed)} />);
    await screen.findByLabelText("Price list file");
    expect(stageNames()).toEqual(["Choose file", "Answer questions", "Review and approve"]);
    expect(screen.queryByRole("region", { name: "Products file columns" })).toBeNull();
  });

  it("shows the saved format count in the sidebar and opens the format view", async () => {
    const api = fakeApi(confirmed);
    renderWithI18n(<AppShell api={api} />);
    const trigger = await screen.findByRole("button", { name: "Output format My system (2 cols)" });
    await userEvent.click(trigger);
    expect(await screen.findByRole("heading", { level: 1, name: "Output format" })).toHaveFocus();
    expect(await screen.findByRole("region", { name: "Products file columns" })).toBeInTheDocument();
    expect(trigger).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("complementary", { name: "Export format" })).toBeNull();
    expect(screen.queryByLabelText("Price list file")).toBeNull();
  });

  it("returns to the import in progress from the sidebar without asking to discard it", async () => {
    const api = fakeApi(confirmed);
    renderWithI18n(<AppShell api={api} />);
    await toPreview();
    await userEvent.click(await screen.findByRole("button", { name: "Change" }));
    await screen.findByRole("region", { name: "Products file columns" });

    await userEvent.click(screen.getByRole("button", { name: "Upload list" }));

    expect(await screen.findByRole("button", { name: "Approve and save" })).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(api.createImport).toHaveBeenCalledTimes(1);
  });

  it("asks before leaving the view with unsaved edits", async () => {
    renderWithI18n(<AppShell api={fakeApi(confirmed)} />);
    await userEvent.click(await screen.findByRole("button", { name: "Output format My system (2 cols)" }));
    const name = await screen.findByLabelText("Name of column 1");
    await userEvent.type(name, " nuevo");

    await userEvent.click(screen.getByRole("button", { name: "Upload list" }));
    const prompt = screen.getByRole("alertdialog");
    expect(prompt).toHaveFocus();
    await userEvent.click(within(prompt).getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(name).toHaveValue("Código nuevo");

    await userEvent.click(screen.getByRole("button", { name: "Upload list" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Discard changes" }));
    expect(await screen.findByLabelText("Price list file")).toBeInTheDocument();
  });

  it("goes straight from Preview to Approve and surfaces a quick Change link before approving", async () => {
    renderWithI18n(<AppShell api={fakeApi(confirmed)} />);
    await toPreview();
    expect(await screen.findByRole("button", { name: "Approve and save" })).toBeInTheDocument();
    expect(screen.getByText("Export format: Your format (2 columns)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(await screen.findByRole("region", { name: "Products file columns" })).toBeInTheDocument();
  });

  it("lets the user give this supplier its own markup, and holds the signature while it is unsaved", async () => {
    const priced: OutputFormat = {
      ...confirmed,
      selling_price_source: "field:selling_price",
      pricing: { markup_percent: "30", round_up_to: null, vat_percent: null },
      columns: [confirmed.columns[0], { ...confirmed.columns[1], name: "PVP", source: "field:selling_price" }],
    };
    const reply = (own: string | null) => ({ supplier: "Ferreteria Ejemplo", markup_percent: own, store_markup_percent: "30" });
    const markups = {
      getSupplierMarkup: vi.fn().mockResolvedValue(reply(null)),
      setSupplierMarkup: vi.fn().mockResolvedValue(reply("45")),
    };
    renderWithI18n(<AppShell api={{ ...fakeApi(priced), ...markups }} />);
    await toPreview();
    await userEvent.click(await screen.findByRole("button", { name: "Use another for this supplier" }));
    expect(screen.getByRole("button", { name: "Approve and save" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Markup on cost for Ferreteria Ejemplo (%)"), "45{Enter}");
    expect(await screen.findByText("Markup for Ferreteria Ejemplo: 45%")).toBeInTheDocument();
    expect(markups.setSupplierMarkup).toHaveBeenCalledWith("Ferreteria Ejemplo", "45");
    expect(screen.getByRole("button", { name: "Approve and save" })).toBeEnabled();
  });

  it("does not ask for a markup when no column carries the selling price", async () => {
    const markups = { getSupplierMarkup: vi.fn(), setSupplierMarkup: vi.fn() };
    renderWithI18n(<AppShell api={{ ...fakeApi(confirmed), ...markups }} />);
    await toPreview();
    expect(await screen.findByRole("button", { name: "Approve and save" })).toBeEnabled();
    expect(markups.getSupplierMarkup).not.toHaveBeenCalled();
  });

  it("offers the store comparison once signed, keeps it between tabs and comes back to it from the format view", async () => {
    const pricing = { markup_percent: null, markup_from: null, round_up_to: null, vat_percent: null, frozen: false };
    const summary = { matched: 0, unmatched_rows: 0, unmatched_items: 0, up: 0, down: 0, same: 0, new: 0, no_price: 0, large_changes: 0, promotions: 0, promotions_below_cost: 0 };
    const matchStore = vi.fn().mockResolvedValue({ import_id: "s1", supplier_name: "Ferreteria Ejemplo", pricing, summary, matched: [], unmatched_rows: [], unmatched_items: [], missing_links: [] });
    renderWithI18n(<AppShell api={{ ...fakeApi(confirmed), matchStore } as ApiClient} />);
    await toPreview();
    expect(screen.queryByRole("tab", { name: "Tiendanube prices" })).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Approve and save" }));
    await userEvent.click(await screen.findByRole("tab", { name: "Tiendanube prices" }));
    await userEvent.upload(screen.getByLabelText("Products file exported from Tiendanube"), new File(["x"], "productos.csv"));
    expect(await screen.findByText("The markup is missing")).toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: "Price changes" }));
    expect(screen.getByText("The markup is missing")).not.toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: "Tiendanube prices" }));
    expect(screen.getByText("The markup is missing")).toBeVisible();
    expect(matchStore).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: "Set VAT and rounding" }));
    expect(await screen.findByRole("region", { name: "Products file columns" })).toBeInTheDocument();
    // The VAT may have changed, so coming back compares the same file again.
    await userEvent.click(screen.getByRole("button", { name: "Back to the store prices" }));
    expect(await screen.findByText("The markup is missing")).toBeVisible();
    expect(matchStore).toHaveBeenCalledTimes(2);
    expect(matchStore.mock.calls[1]).toEqual(matchStore.mock.calls[0]);

    await userEvent.click(screen.getByRole("button", { name: "Set VAT and rounding" }));
    await userEvent.click(screen.getByRole("button", { name: "Upload list" }));
    expect(await screen.findByText("The markup is missing")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Upload list" }));
    expect(await screen.findByLabelText("Price list file")).toBeInTheDocument();
  });

  it("does not offer the store comparison when the server has none", async () => {
    renderWithI18n(<AppShell api={fakeApi(confirmed)} />);
    await toPreview();
    await userEvent.click(await screen.findByRole("button", { name: "Approve and save" }));
    expect(await screen.findByRole("tab", { name: "Price changes" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Tiendanube prices" })).toBeNull();
  });

  it("shows standard format label when no custom format is stored", async () => {
    renderWithI18n(<AppShell api={fakeApi(null)} />);
    expect(await screen.findByRole("button", { name: "Output format Standard" })).toBeInTheDocument();
    await toPreview();
    expect(await screen.findByText("Export format: Pricor standard columns")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve and save" })).toBeInTheDocument();
  });

  it("addresses the user as vos in Spanish", async () => {
    renderWithI18n(<AppShell api={fakeApi(confirmed)} />, "es");
    expect(await screen.findByRole("button", { name: "Formato de salida Mi sistema (2 col.)" })).toBeInTheDocument();
    await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Ferreteria Ejemplo");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));
    expect(await screen.findByText("Formato de exportación: Tu formato (2 columnas)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cambiar" })).toBeInTheDocument();
  });

  it("hides the format button when the server offers no output format API", async () => {
    const { getOutputFormat: _a, uploadOutputFormat: _b, confirmOutputFormat: _c, defineOutputFormat: _d, deleteOutputFormat: _e, ...plain } = fakeApi(null);
    renderWithI18n(<AppShell api={plain} />);
    await screen.findByLabelText("Price list file");
    expect(screen.queryByRole("button", { name: /Output format/ })).toBeNull();
    expect(stageNames()).toEqual(["Choose file", "Answer questions", "Review and approve"]);
  });
});
