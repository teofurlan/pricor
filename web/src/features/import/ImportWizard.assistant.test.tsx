import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  type ApiClient,
  type AssistantApiClient,
  type MemoryApiClient,
  type OutputFormatApiClient,
  type WorkspaceApiClient,
} from "../../shared/api/client";
import { ServerConfigProvider } from "../../shared/api/serverConfig";
import { I18nProvider } from "../../shared/i18n";
import { previewItem, previewPage, priceReport, question, session } from "../../test/fixtures";
import { ImportWizard } from "./ImportWizard";

function fakeApi(): ApiClient & AssistantApiClient & MemoryApiClient & OutputFormatApiClient {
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
    report: vi.fn(unexpected("report")),
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "En pesos.", suggested_option: "ARS" }),
    askAssistant: vi.fn().mockResolvedValue({ reply: "Todo en orden.", citations: [] }),
    exportUrl: () => "",
    rejectedUrl: () => "",
    reportUrl: () => "",
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
    listMemories: vi.fn().mockResolvedValue([]),
    createMemoryNote: vi.fn(unexpected("createMemoryNote")),
    rememberSuggestion: vi.fn(unexpected("rememberSuggestion")),
    editMemory: vi.fn(unexpected("editMemory")),
    deleteMemory: vi.fn(unexpected("deleteMemory")),
    getOutputFormat: vi.fn().mockResolvedValue(null),
    uploadOutputFormat: vi.fn(unexpected("uploadOutputFormat")),
    confirmOutputFormat: vi.fn(unexpected("confirmOutputFormat")),
    defineOutputFormat: vi.fn(unexpected("defineOutputFormat")),
    deleteOutputFormat: vi.fn(unexpected("deleteOutputFormat")),
    setOutputPricing: vi.fn(unexpected("setOutputPricing")),
    setOutputStyle: vi.fn(unexpected("setOutputStyle")),
  };
}

describe("ImportWizard global in-app assistant (#43)", () => {
  beforeEach(() => localStorage.clear());

  it("opens from the sidebar, keeps screen_guide non-clickable, and highlights the cited note on memory click", async () => {
    const api = fakeApi();
    api.listMemories = vi.fn().mockResolvedValue([
      {
        id: "m1",
        text: "Acme da 10% contado",
        supplier_name: "Acme",
        source: "user_note",
        created_at: "2026-12-05T10:00:00Z",
        updated_at: "2026-12-05T10:00:00Z",
      },
    ]);
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "Guardaste una nota sobre Acme.",
      citations: [
        {
          id: "C1",
          kind: "screen_guide",
          label: "Pantalla actual",
          detail: "Paso de carga",
          supplier_name: null,
          session_id: null,
          file_name: null,
          sheet_name: null,
          row_number: null,
          supplier_code: null,
          plan_version: null,
          memory_id: null,
        },
        {
          id: "C2",
          kind: "memory",
          label: "Memoria · Acme",
          detail: "Acme da 10% contado",
          supplier_name: "Acme",
          session_id: null,
          file_name: null,
          sheet_name: null,
          row_number: null,
          supplier_code: null,
          plan_version: null,
          memory_id: "m1",
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));

    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Qué notas tengo?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    expect(api.askAssistant).toHaveBeenCalledWith({
      message: "¿Qué notas tengo?",
      screen: "upload",
      language: "es",
      session_id: null,
      supplier_name: null,
      history: [],
    });
    expect(await within(drawer).findByText("Guardaste una nota sobre Acme.")).toBeInTheDocument();

    // screen_guide stays static text (never a dead button).
    expect(within(drawer).getByText("Pantalla actual")).toBeInTheDocument();
    expect(within(drawer).queryByRole("button", { name: /Pantalla actual/ })).toBeNull();

    // Clicking the memory citation opens Notes, closes Assistant, and highlights the cited note.
    await userEvent.click(within(drawer).getByRole("button", { name: /Ir a la fuente: Memoria · Acme/ }));
    const notesDrawer = await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ });
    expect(screen.queryByRole("complementary", { name: "Asistente de Pricor" })).toBeNull();
    const noteCard = await within(notesDrawer).findByRole("article", { name: "Acme da 10% contado" });
    expect(noteCard.className).toContain("memory-card--highlighted");
  });

  it("loads a historical approved import and selects the cited row when clicking a price_record citation", async () => {
    const api = fakeApi();
    const approvedSession = session({
      id: "hist-9",
      supplier_name: "Bulonera Sur",
      status: "approved",
      approved: true,
      questions: [],
    });
    api.getImport = vi.fn().mockResolvedValue(approvedSession);
    api.preview = vi.fn().mockResolvedValue(
      previewPage({
        items: [
          {
            row_number: 2,
            status: "accepted",
            original: ["B1", "Arandela", "50"],
            trace: [{ step: "raw", value: "50" }],
            record: { supplier_code: "B1", description: "Arandela", unit_cost_net: "50", currency: "ARS" },
            reasons: [],
          },
          {
            row_number: 14,
            status: "accepted",
            original: ["A100", "Tornillo 8mm", "125"],
            trace: [{ step: "raw", value: "125" }],
            record: { supplier_code: "A100", description: "Tornillo 8mm", unit_cost_net: "125", currency: "ARS" },
            reasons: [],
          },
        ],
      }),
    );
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "Bulonera Sur vende A100 a 125 ARS.",
      citations: [
        {
          id: "C1",
          kind: "price_record",
          label: "Bulonera Sur · 2026-12-05 · Fila 14",
          detail: "A100 — Tornillo 8mm: 125 ARS",
          supplier_name: "Bulonera Sur",
          session_id: "hist-9",
          file_name: null,
          sheet_name: null,
          row_number: 14,
          supplier_code: "A100",
          plan_version: null,
          memory_id: null,
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));

    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Cuánto sale A100?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    await userEvent.click(await within(drawer).findByRole("button", { name: /Ir a la fuente: Bulonera Sur/ }));
    expect(api.getImport).toHaveBeenCalledWith("hist-9");
    expect(await screen.findByRole("button", { name: "Fila 14", pressed: true })).toBeInTheDocument();
  });

  it("shows clean unavailable notice on 503 model_unavailable and lets the user retry", async () => {
    const api = fakeApi();
    api.askAssistant = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(503, "model_unavailable", "Ollama offline"))
      .mockResolvedValueOnce({ reply: "Ya volvió el modelo.", citations: [] });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));

    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.click(within(drawer).getByRole("button", { name: "¿Qué proveedores tengo guardados?" }));

    expect(await within(drawer).findByText("Asistente no disponible en este momento")).toBeInTheDocument();
    await userEvent.click(within(drawer).getByRole("button", { name: "Reintentar" }));
    expect(within(drawer).getByLabelText("Consultar al asistente de Pricor")).toBeInTheDocument();
  });

  it("navigates to Preview filtered by product code when clicking a session_row citation", async () => {
    const api = fakeApi();
    api.createImport = vi
      .fn()
      .mockResolvedValue(
        session({ id: "s42", supplier_name: "Acme", status: "ready_for_preview", questions: [] }),
      );
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "El código A100 figura en la fila 2.",
      citations: [
        {
          id: "C1",
          kind: "session_row",
          label: "lista.csv · Fila 2",
          detail: "A100 — Tornillo (100 ARS)",
          supplier_name: "Acme",
          session_id: "s42",
          file_name: "lista.csv",
          sheet_name: "Hoja1",
          row_number: 2,
          row_status: "accepted",
          supplier_code: "A100",
          plan_version: null,
          memory_id: null,
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));

    expect(await screen.findByRole("heading", { name: "Todo listo para firmar" })).toBeInTheDocument();

    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Dónde está A100?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    expect(api.askAssistant).toHaveBeenCalledWith(
      expect.objectContaining({ screen: "preview", session_id: "s42", supplier_name: "Acme" }),
    );
    await userEvent.click(await within(drawer).findByRole("button", { name: /Ir a la fuente: lista\.csv · Fila 2/ }));

    // Closes drawer and loads preview filtered to A100 targeting row 2.
    expect(screen.queryByRole("complementary", { name: "Asistente de Pricor" })).toBeNull();
    expect(api.preview).toHaveBeenCalledWith("s42", 0, 50, { query: "A100", status: "all" }, 2);
  });

  it("coexists with per-question wizard help and keeps drawers mutually exclusive", async () => {
    const api = fakeApi();
    api.createImport = vi.fn().mockResolvedValue(session({ questions: [question()] }));

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));

    // Open per-question help first.
    await userEvent.click(await screen.findByRole("button", { name: "¿Tiene dudas? Consultar al asistente" }));
    expect(await screen.findByRole("complementary", { name: "Asistente" })).toBeInTheDocument();

    // Opening global assistant closes per-question help.
    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    expect(await screen.findByRole("complementary", { name: "Asistente de Pricor" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Asistente" })).toBeNull();

    // Re-opening per-question help closes global assistant.
    await userEvent.click(screen.getByRole("button", { name: "¿Tiene dudas? Consultar al asistente" }));
    expect(await screen.findByRole("complementary", { name: "Asistente" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Asistente de Pricor" })).toBeNull();
  });

  it("never triggers approve on Ctrl+Enter inside the assistant input while on the remito", async () => {
    const api = fakeApi();
    const ready = session({ id: "s42", supplier_name: "Acme", status: "ready_for_preview", questions: [] });
    api.createImport = vi.fn().mockResolvedValue(ready);
    api.approve = vi.fn().mockResolvedValue({ ...ready, approved: true, status: "approved" });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));
    expect(await screen.findByRole("heading", { name: "Todo listo para firmar" })).toBeInTheDocument();

    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    const input = within(drawer).getByLabelText("Consultar al asistente de Pricor");

    fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
    expect(api.approve).not.toHaveBeenCalled();

    // Closing the assistant restores Ctrl+Enter approval on the remito.
    await userEvent.click(within(drawer).getByRole("button", { name: /Cerrar/ }));
    fireEvent.keyDown(window, { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("s42"));
  });

  it("keeps header/ignored session_row citations non-clickable and requests target page for rejected rows", async () => {
    const api = fakeApi();
    api.createImport = vi.fn().mockResolvedValue(
      session({ id: "s42", supplier_name: "Acme", status: "ready_for_preview", questions: [] }),
    );
    api.preview = vi.fn().mockImplementation(async (_id, _offset, _limit, filter, rowNumber) => {
      if (filter?.status === "rejected" && rowNumber === 53) {
        return previewPage({
          offset: 50,
          limit: 50,
          total_items: 55,
          items: [
            previewItem({ row_number: 51, status: "rejected", record: null, trace: [], reasons: ["bad"] }),
            previewItem({ row_number: 53, status: "rejected", record: null, trace: [], reasons: ["bad"] }),
          ],
        });
      }
      return previewPage();
    });
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "La fila 1 es encabezado, la fila 4 está ignorada y la fila 53 fue rechazada.",
      citations: [
        {
          id: "C1",
          kind: "session_row",
          label: "lista.csv · Fila 1",
          detail: "Codigo | Descripcion | Precio",
          supplier_name: "Acme",
          session_id: "s42",
          file_name: "lista.csv",
          sheet_name: "Hoja1",
          row_number: 1,
          row_status: "raw",
          supplier_code: null,
          plan_version: null,
          memory_id: null,
        },
        {
          id: "C2",
          kind: "session_row",
          label: "lista.csv · Fila 4",
          detail: "Nota ignorada",
          supplier_name: "Acme",
          session_id: "s42",
          file_name: "lista.csv",
          sheet_name: "Hoja1",
          row_number: 4,
          row_status: "ignored",
          supplier_code: null,
          plan_version: null,
          memory_id: null,
        },
        {
          id: "C3",
          kind: "session_row",
          label: "lista.csv · Fila 53",
          detail: "Precio inválido",
          supplier_name: "Acme",
          session_id: "s42",
          file_name: "lista.csv",
          sheet_name: "Hoja1",
          row_number: 53,
          row_status: "rejected",
          supplier_code: null,
          plan_version: null,
          memory_id: null,
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));
    expect(await screen.findByRole("heading", { name: "Todo listo para firmar" })).toBeInTheDocument();

    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Qué pasó con la fila 53?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    // Raw header and ignored rows render without clickable buttons.
    expect(await within(drawer).findByText("lista.csv · Fila 1")).toBeInTheDocument();
    expect(within(drawer).queryByRole("button", { name: /Fila 1/ })).toBeNull();
    expect(within(drawer).getByText("lista.csv · Fila 4")).toBeInTheDocument();
    expect(within(drawer).queryByRole("button", { name: /Fila 4/ })).toBeNull();

    // Rejected row 53 IS clickable and requests its exact filtered page via row_number=53.
    await userEvent.click(within(drawer).getByRole("button", { name: /Ir a la fuente: lista\.csv · Fila 53/ }));
    expect(api.preview).toHaveBeenCalledWith("s42", 0, 50, { query: "", status: "rejected" }, 53);
    expect(await screen.findByRole("button", { name: "Fila 53", pressed: true })).toBeInTheDocument();
  });

  it("opens the comparison report in preview for unsigned sessions without entering approve", async () => {
    const api = fakeApi();
    api.createImport = vi.fn().mockResolvedValue(
      session({ id: "s42", supplier_name: "Acme", status: "ready_for_preview", approved: false, questions: [] }),
    );
    api.report = vi.fn().mockResolvedValue(priceReport());
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "Subieron varios precios respecto a la lista anterior.",
      citations: [
        {
          id: "C1",
          kind: "price_record",
          label: "Acme · Cambios de precios",
          detail: "+1 / -0, 1 anomalías, 0 nuevos, 0 discontinuados",
          supplier_name: "Acme",
          session_id: "s42",
          file_name: null,
          sheet_name: null,
          row_number: null,
          supplier_code: null,
          plan_version: null,
          memory_id: null,
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));
    expect(await screen.findByRole("heading", { name: "Todo listo para firmar" })).toBeInTheDocument();

    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Qué cambió?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    await userEvent.click(await within(drawer).findByRole("button", { name: /Ir a la fuente: Acme · Cambios de precios/ }));

    // Opens the comparison report view inside preview (with back-to-summary button), never signed approve tabs.
    expect(await screen.findByRole("button", { name: "Volver al resumen" })).toBeInTheDocument();
    expect(screen.queryByRole("tablist")).toBeNull();
    expect(await screen.findByText(/A1/)).toBeInTheDocument();
  });

  it("discards a stale historical getImport response if the user resets before it resolves", async () => {
    const api = fakeApi();
    let resolveHistory!: (value: ReturnType<typeof session>) => void;
    api.getImport = vi.fn().mockImplementation(
      () => new Promise((resolve) => { resolveHistory = resolve; }),
    );
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "Bulonera Sur vende A100 a 125 ARS.",
      citations: [
        {
          id: "C1",
          kind: "price_record",
          label: "Bulonera Sur · 2026-12-05 · Fila 14",
          detail: "A100 — Tornillo: 125 ARS",
          supplier_name: "Bulonera Sur",
          session_id: "hist-9",
          file_name: null,
          sheet_name: null,
          row_number: 14,
          supplier_code: "A100",
          plan_version: null,
          memory_id: null,
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Cuánto sale A100?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    await userEvent.click(await within(drawer).findByRole("button", { name: /Ir a la fuente: Bulonera Sur/ }));
    expect(api.getImport).toHaveBeenCalledWith("hist-9");

    // User clicks "Cargar lista" in the sidebar while getImport is still pending.
    await userEvent.click(within(sidebar).getByRole("button", { name: "Cargar lista" }));

    // Historical import finally resolves late -> must be discarded without leaving upload step.
    resolveHistory(
      session({ id: "hist-9", supplier_name: "Bulonera Sur", status: "approved", approved: true, questions: [] }),
    );
    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
    expect(screen.getByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
  });

  it("refreshes MemoryPanelContainer when a cited note was added after initial mount", async () => {
    const api = fakeApi();
    const newNote = {
      id: "m-new",
      text: "Descuento especial 15%",
      supplier_name: "Acme",
      source: "user_note" as const,
      created_at: "2026-12-07T10:00:00Z",
      updated_at: "2026-12-07T10:00:00Z",
    };
    api.listMemories = vi.fn().mockResolvedValueOnce([]).mockResolvedValueOnce([newNote]);
    api.askAssistant = vi.fn().mockResolvedValue({
      reply: "Guardaste una nota de descuento.",
      citations: [
        {
          id: "C1",
          kind: "memory",
          label: "Memoria · Acme",
          detail: "Descuento especial 15%",
          supplier_name: "Acme",
          session_id: null,
          file_name: null,
          sheet_name: null,
          row_number: null,
          supplier_code: null,
          plan_version: null,
          memory_id: "m-new",
        },
      ],
    });

    render(<I18nProvider><ImportWizard api={api} /></I18nProvider>);
    await waitFor(() => expect(api.listMemories).toHaveBeenCalledTimes(1));

    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
    const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
    await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Qué nota guardé?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

    await userEvent.click(await within(drawer).findByRole("button", { name: /Ir a la fuente: Memoria · Acme/ }));

    const notesDrawer = await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ });
    const card = await within(notesDrawer).findByRole("article", { name: "Descuento especial 15%" });
    expect(card.className).toContain("memory-card--highlighted");
    expect(api.listMemories).toHaveBeenCalledTimes(2);
  });

  it("resets AssistantContainer thread on workspace switch while preserving it within the same workspace", async () => {
    const TOKEN_A = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    const TOKEN_B = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";
    (window as unknown as { __pricorGooglePrompt?: (cb: (cred: string) => void) => void }).__pricorGooglePrompt = (cb) => {
      cb("cred-switch");
    };
    const api: ApiClient & AssistantApiClient & MemoryApiClient & OutputFormatApiClient & WorkspaceApiClient = {
      ...fakeApi(),
      config: vi.fn().mockResolvedValue({
        model_provider: "gemini",
        demo: false,
        workspaces: true,
        google_client_id: "gid-1",
      }),
      workspace: vi.fn().mockResolvedValue({ link: `https://pricor.test/app#w=${TOKEN_A}`, account: null }),
      currentWorkspace: vi.fn().mockResolvedValue({ link: `https://pricor.test/app#w=${TOKEN_A}`, account: null }),
      claimWorkspace: vi.fn().mockResolvedValue({ link: `https://pricor.test/app#w=${TOKEN_A}`, account: null }),
      googleSignIn: vi.fn().mockResolvedValue({
        status: "switched",
        link: `https://pricor.test/app#w=${TOKEN_B}`,
        account: { email: "ana@example.com" },
      }),
      askAssistant: vi.fn().mockResolvedValue({ reply: "Dato secreto del workspace A.", citations: [] }),
    };

    try {
      render(
        <I18nProvider>
          <ServerConfigProvider api={api}>
            <ImportWizard api={api} />
          </ServerConfigProvider>
        </I18nProvider>,
      );

      await screen.findByRole("button", { name: "Continuar con Google" });
      const sidebar = screen.getByRole("navigation", { name: "Principal" });
      await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));

      let drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
      await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Qué hay en A?");
      await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));
      expect(await within(drawer).findByText("Dato secreto del workspace A.")).toBeInTheDocument();

      // Closing and reopening within the same workspace preserves the thread.
      await userEvent.click(within(drawer).getByRole("button", { name: /Cerrar/ }));
      await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
      drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
      expect(within(drawer).getByText("Dato secreto del workspace A.")).toBeInTheDocument();
      await userEvent.click(within(drawer).getByRole("button", { name: /Cerrar/ }));

      // Switching workspace via Google sign-in resets AssistantContainer and discards workspace A's thread.
      await userEvent.click(screen.getByRole("button", { name: "Continuar con Google" }));
      await screen.findByText(/ana@example\.com/);

      await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));
      drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
      expect(within(drawer).queryByText("Dato secreto del workspace A.")).toBeNull();
    } finally {
      delete (window as unknown as { __pricorGooglePrompt?: unknown }).__pricorGooglePrompt;
    }
  });

  it("discards a pending historical getImport if Google link allocates a new workspace link", async () => {
    const TOKEN_A = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    const TOKEN_C = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC";
    let resolveHistory!: (value: ReturnType<typeof session>) => void;
    let resolveGoogle!: (value: { status: "linked"; link: string; account: { email: string } }) => void;
    (window as unknown as { __pricorGooglePrompt?: (cb: (cred: string) => void) => void }).__pricorGooglePrompt = (cb) => {
      cb("cred-link");
    };
    const api: ApiClient & AssistantApiClient & MemoryApiClient & OutputFormatApiClient & WorkspaceApiClient = {
      ...fakeApi(),
      config: vi.fn().mockResolvedValue({
        model_provider: "gemini",
        demo: false,
        workspaces: true,
        google_client_id: "gid-1",
      }),
      workspace: vi.fn().mockResolvedValue({ link: `https://pricor.test/app#w=${TOKEN_A}`, account: null }),
      currentWorkspace: vi.fn().mockResolvedValue({ link: `https://pricor.test/app#w=${TOKEN_A}`, account: null }),
      claimWorkspace: vi.fn().mockResolvedValue({ link: `https://pricor.test/app#w=${TOKEN_A}`, account: null }),
      googleSignIn: vi.fn().mockImplementation(
        () => new Promise((resolve) => { resolveGoogle = resolve; }),
      ),
      getImport: vi.fn().mockImplementation(
        () => new Promise((resolve) => { resolveHistory = resolve; }),
      ),
      askAssistant: vi.fn().mockResolvedValue({
        reply: "Bulonera Sur vende A100.",
        citations: [
          {
            id: "C1",
            kind: "price_record",
            label: "Bulonera Sur · 2026-12-05 · Fila 14",
            detail: "A100 — Tornillo: 125 ARS",
            supplier_name: "Bulonera Sur",
            session_id: "hist-old-ws",
            file_name: null,
            sheet_name: null,
            row_number: 14,
            supplier_code: "A100",
            plan_version: null,
            memory_id: null,
          },
        ],
      }),
    };

    try {
      render(
        <I18nProvider>
          <ServerConfigProvider api={api}>
            <ImportWizard api={api} />
          </ServerConfigProvider>
        </I18nProvider>,
      );

      const googleBtn = await screen.findByRole("button", { name: "Continuar con Google" });
      const sidebar = screen.getByRole("navigation", { name: "Principal" });
      await userEvent.click(within(sidebar).getByRole("button", { name: "Asistente" }));

      const drawer = await screen.findByRole("complementary", { name: "Asistente de Pricor" });
      await userEvent.type(within(drawer).getByLabelText("Consultar al asistente de Pricor"), "¿Cuánto sale A100?");
      await userEvent.click(within(drawer).getByRole("button", { name: "Consultar" }));

      // Start Google sign-in and historical citation fetch concurrently.
      await userEvent.click(googleBtn);
      await userEvent.click(await within(drawer).findByRole("button", { name: /Ir a la fuente: Bulonera Sur/ }));
      expect(api.getImport).toHaveBeenCalledWith("hist-old-ws");

      // Google finishes with status "linked" on a newly allocated workspace token C.
      resolveGoogle({
        status: "linked",
        link: `https://pricor.test/app#w=${TOKEN_C}`,
        account: { email: "ana@example.com" },
      });
      await screen.findByText(/ana@example\.com/);

      // Historical import from old workspace resolves late -> must be discarded.
      resolveHistory(
        session({ id: "hist-old-ws", supplier_name: "Bulonera Sur", status: "approved", approved: true, questions: [] }),
      );
      await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
      expect(screen.getByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
    } finally {
      delete (window as unknown as { __pricorGooglePrompt?: unknown }).__pricorGooglePrompt;
    }
  });
});
