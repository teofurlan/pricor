import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../../shared/api/client";
import type { Activity, ActivityChanges, ActivityImport } from "../../shared/api/types";
import { I18nProvider } from "../../shared/i18n";
import { ImportWizard } from "./ImportWizard";

function baseApi(): ApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn(unexpected("createImport")), getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")), setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")), setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")), preview: vi.fn(unexpected("preview")),
    approve: vi.fn(unexpected("approve")), report: vi.fn(unexpected("report")),
    listSheets: vi.fn().mockResolvedValue([]), getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    exportUrl: () => "", rejectedUrl: () => "", reportUrl: () => "",
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
  } as ApiClient;
}

function withActivity(activity: () => Promise<Activity>): ApiClient {
  return { ...baseApi(), activity: vi.fn(activity) };
}

const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();

function changes(increases: number, top: ActivityChanges["top_increases"]): ActivityChanges {
  return { increases, decreases: 0, new_products: 0, discontinued: 0, top_increases: top };
}

function approved(id: string, supplier: string, days: number, withChanges: ActivityChanges | null): ActivityImport {
  return {
    import_id: id, supplier_name: supplier, approved_at: daysAgo(days), product_count: 10,
    previous_import: withChanges ? { import_id: "p", approved_at: daysAgo(days + 30), product_count: 10 } : null,
    changes: withChanges,
  };
}

const thisWeek: Activity = {
  imports: [
    approved("a", "Bulonera Rosario", 1, changes(3, [
      { supplier_code: "T1", description: "Tarugo nylon 8 mm", previous_cost: "2300.00", current_cost: "2553.00", change_pct: "11.00" },
      { supplier_code: "L1", description: "Llave térmica bipolar", previous_cost: "14200.00", current_cost: "15904.00", change_pct: "12.00" },
    ])),
    approved("b", "Distribución Masiva", 3, changes(2, [
      { supplier_code: "C1", description: "Cinta aisladora", previous_cost: "100.00", current_cost: "118.00", change_pct: "18.00" },
    ])),
    approved("c", "Bulonera Rosario", 30, changes(40, [
      { supplier_code: "OLD", description: "Producto viejo", previous_cost: "1.00", current_cost: "9.00", change_pct: "800.00" },
    ])),
  ],
  suppliers: [
    { supplier_name: "Bulonera Rosario", last_approved_at: "2026-10-25T12:00:00Z" },
    { supplier_name: "Distribución Masiva", last_approved_at: "2026-10-20T12:00:00Z" },
  ],
};

function renderApp(api: ApiClient) {
  return render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
}

describe("Home view (Inicio)", () => {
  beforeEach(() => localStorage.clear());

  it("opens on Home with the weekly count, the top increases and the suppliers", async () => {
    renderApp(withActivity(() => Promise.resolve(thisWeek)));
    expect(await screen.findByRole("heading", { level: 1, name: /Buen/ })).toBeInTheDocument();
    expect(screen.getByText(/Esta semana subieron/)).toHaveTextContent("Esta semana subieron 5 productos");
    expect(screen.queryByLabelText("Archivo de la lista de precios")).toBeNull();

    const card = screen.getByRole("region", { name: "Lo que más subió" });
    const rows = within(card).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining("Cinta aisladora"),
      expect.stringContaining("Llave térmica bipolar"),
      expect.stringContaining("Tarugo nylon 8 mm"),
    ]);
    expect(rows[0]).toHaveTextContent("Distribución Masiva");
    expect(rows[0]).toHaveTextContent("$ 118,00");
    expect(rows[0]).toHaveTextContent("+18,00 %");
    expect(rows[1]).toHaveTextContent("$ 15.904,00");
    expect(within(card).queryByText(/Producto viejo/)).toBeNull();

    const suppliers = screen.getByRole("region", { name: "Sus proveedores" });
    expect(within(suppliers).getByText("Bulonera Rosario").closest("li")).toHaveTextContent("25/10/2026");
    expect(within(suppliers).getByText("Distribución Masiva").closest("li")).toHaveTextContent("20/10/2026");
    expect(screen.queryByText(/Pregúntele/)).toBeNull();
  });

  it("says plainly when nothing rose this week", async () => {
    renderApp(withActivity(() => Promise.resolve({
      imports: [approved("a", "Bulonera Rosario", 1, changes(0, []))],
      suppliers: [{ supplier_name: "Bulonera Rosario", last_approved_at: daysAgo(1) }],
    })));
    expect(await screen.findByText("Esta semana no subió ningún producto.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Lo que más subió" })).toBeNull();
  });

  it("invites the first list when nothing is approved yet, showing the 3-step guide and output format link", async () => {
    const api = {
      ...withActivity(() => Promise.resolve({ imports: [], suppliers: [] })),
      getOutputFormat: vi.fn().mockResolvedValue(null),
    } as ApiClient;
    renderApp(api);
    expect(await screen.findByText("Cargue su primera lista de precios para empezar.")).toBeInTheDocument();
    expect(screen.queryByText(/Esta semana subieron/)).toBeNull();
    expect(screen.getByRole("button", { name: /Cargar lista nueva/ })).toBeInTheDocument();

    const guide = screen.getByRole("region", { name: "Cómo funciona" });
    expect(within(guide).getAllByRole("listitem")).toHaveLength(3);

    const formatCard = screen.getByRole("region", { name: "Formato de salida" });
    await userEvent.click(within(formatCard).getByRole("button", { name: /Configurar formato/ }));
    expect(await screen.findByRole("complementary", { name: "Formato de exportación" })).toBeInTheDocument();
  });

  it("shows recent approved lists when there are imports but no weekly increases", async () => {
    renderApp(withActivity(() => Promise.resolve({
      imports: [approved("a", "Bulonera Rosario", 10, null)],
      suppliers: [{ supplier_name: "Bulonera Rosario", last_approved_at: daysAgo(10) }],
    })));
    expect(await screen.findByText("Esta semana no cargó listas nuevas.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Lo que más subió" })).toBeNull();

    const recent = screen.getByRole("region", { name: "Últimas listas aprobadas" });
    expect(within(recent).getByText("Bulonera Rosario")).toBeInTheDocument();
    expect(within(recent).getByText(/10 productos/)).toBeInTheDocument();
  });

  it("shows a loading state distinct from empty and error while /activity is pending", () => {
    renderApp(withActivity(() => new Promise(() => {})));
    expect(screen.getByRole("status")).toHaveTextContent("Buscando su actividad reciente…");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("region", { name: "Cómo funciona" })).toBeNull();
  });

  it("shows a short message with retry and still offers to load a list when /activity fails", async () => {
    const activity = vi.fn()
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce({ imports: [], suppliers: [] });
    renderApp(withActivity(activity));
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos traer la actividad reciente.");
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("region", { name: "Cómo funciona" })).toBeInTheDocument();
    expect(activity).toHaveBeenCalledTimes(2);

    await userEvent.click(screen.getByRole("button", { name: /Cargar lista nueva/ }));
    expect(await screen.findByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
  });

  it("reaches the upload step from the card and from the sidebar, and back home with fresh data", async () => {
    const api = withActivity(() => Promise.resolve(thisWeek));
    renderApp(api);
    await screen.findByText(/Esta semana subieron/);
    await userEvent.click(screen.getByRole("button", { name: /Cargar lista nueva/ }));
    expect(await screen.findByLabelText("Archivo de la lista de precios")).toBeInTheDocument();

    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Inicio" }));
    expect(await screen.findByText(/Esta semana subieron/)).toBeInTheDocument();
    expect(api.activity).toHaveBeenCalledTimes(2);

    await userEvent.click(within(sidebar).getByRole("button", { name: "Cargar lista" }));
    expect(await screen.findByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
  });

  it("still opens on the upload step when the client has no activity endpoint", async () => {
    renderApp(baseApi());
    expect(await screen.findByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
    expect(screen.queryByText(/Esta semana/)).toBeNull();
  });
});
