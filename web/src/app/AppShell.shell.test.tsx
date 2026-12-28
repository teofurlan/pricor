import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiClient, MemoryApiClient, OutputFormatApiClient } from "../shared/api/client";
import { I18nProvider } from "../shared/i18n";
import { question, session } from "../test/fixtures";
import { AppShell } from "./AppShell";

function fakeApi(): ApiClient & MemoryApiClient & OutputFormatApiClient {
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
    listMemories: vi.fn().mockResolvedValue([]), createMemoryNote: vi.fn(unexpected("createMemoryNote")),
    rememberSuggestion: vi.fn(unexpected("rememberSuggestion")), editMemory: vi.fn(unexpected("editMemory")),
    deleteMemory: vi.fn(unexpected("deleteMemory")),
    getOutputFormat: vi.fn().mockResolvedValue(null), uploadOutputFormat: vi.fn(unexpected("uploadOutputFormat")),
    confirmOutputFormat: vi.fn(unexpected("confirmOutputFormat")), defineOutputFormat: vi.fn(unexpected("defineOutputFormat")),
    deleteOutputFormat: vi.fn(unexpected("deleteOutputFormat")),
    setOutputPricing: vi.fn(unexpected("setOutputPricing")),
    setOutputStyle: vi.fn(unexpected("setOutputStyle")),
  };
}

describe("ImportWizard shell (Sereno, Spanish only)", () => {
  beforeEach(() => localStorage.clear());

  it("is Spanish even when the browser stored English, and renders no language toggle", async () => {
    localStorage.setItem("pricor.language", "en");
    render(<I18nProvider><AppShell api={fakeApi()} /></I18nProvider>);
    expect(await screen.findByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("es");
    expect(screen.queryByRole("group", { name: /Idioma|Language/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "EN" })).toBeNull();
    expect(screen.queryByRole("button", { name: "ES" })).toBeNull();
    expect(screen.queryByLabelText("Price list file")).toBeNull();
  });

  it("offers the sidebar items, the privacy note, and opens the format view and the notes drawer", async () => {
    render(<I18nProvider><AppShell api={fakeApi()} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    const navList = within(sidebar).getByRole("list");
    expect(within(sidebar).getByText("Pricor")).toBeInTheDocument();
    expect(within(navList).getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Inicio",
      "Cargar lista",
      "Formato de salida Estándar",
      "Notas",
    ]);
    expect(within(sidebar).getByText("Sus listas no salen de esta computadora.")).toBeInTheDocument();

    await userEvent.click(within(navList).getByRole("button", { name: /Formato de salida/ }));
    expect(await screen.findByRole("region", { name: "Columnas del archivo de productos" })).toBeInTheDocument();
    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();
  });

  it("keeps the notes drawer over the format view", async () => {
    render(<I18nProvider><AppShell api={fakeApi()} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    const navList = within(sidebar).getByRole("list");

    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();

    await userEvent.click(within(navList).getByRole("button", { name: /Formato de salida/ }));
    expect(await screen.findByRole("region", { name: "Columnas del archivo de productos" })).toBeInTheDocument();

    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Columnas del archivo de productos" })).toBeInTheDocument();
  });

  it("collapses and expands the left sidebar into icon-only mode", async () => {
    render(<I18nProvider><AppShell api={fakeApi()} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    const toggle = within(sidebar).getByRole("button", { name: "Ocultar barra lateral" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");

    await userEvent.click(toggle);
    expect(within(sidebar).getByRole("button", { name: "Mostrar barra lateral" })).toHaveAttribute("aria-expanded", "false");
    expect(sidebar.className).toContain("sidebar--collapsed");
    expect(within(sidebar).getByRole("button", { name: "Inicio" })).toBeInTheDocument();
    expect(within(sidebar).getByRole("button", { name: "Cargar lista" })).toBeInTheDocument();
  });

  it("leads both Inicio and Cargar lista to the upload step", async () => {
    render(<I18nProvider><AppShell api={fakeApi()} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    for (const name of ["Inicio", "Cargar lista"]) {
      await userEvent.click(within(sidebar).getByRole("button", { name }));
      expect(screen.getByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
    }
  });

  it("hides the format and notes items when the server offers neither", async () => {
    const { listMemories: _a, createMemoryNote: _b, rememberSuggestion: _c, editMemory: _d, deleteMemory: _e, getOutputFormat: _f, uploadOutputFormat: _g, confirmOutputFormat: _h, defineOutputFormat: _i, deleteOutputFormat: _j, ...plain } = fakeApi();
    render(<I18nProvider><AppShell api={plain} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    const navList = within(sidebar).getByRole("list");
    expect(within(navList).getAllByRole("button").map((button) => button.textContent)).toEqual(["Inicio", "Cargar lista"]);
  });

  it("opens the per-question assistant in a right drawer mutually exclusive with Format and Notes", async () => {
    const api = fakeApi();
    api.createImport = vi.fn().mockResolvedValue(session({ questions: [question()] }));
    api.askQuestion = vi.fn().mockResolvedValue({ reply: "En listas locales suele ser pesos argentinos.", suggested_option: "ARS" });
    Object.assign(api, { askAssistant: vi.fn() });

    render(<I18nProvider><AppShell api={api} /></I18nProvider>);
    await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));

    // Inline chat is not shown in the card by default; trigger button is visible.
    expect(await screen.findByRole("button", { name: "¿Tiene dudas? Consultar al asistente" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Consultar al asistente sobre esta pregunta")).toBeNull();

    const sidebar = screen.getByRole("navigation", { name: "Principal" });
    const navList = within(sidebar).getByRole("list");

    // Open Notes first, then open Assistant -> Notes must close.
    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "¿Tiene dudas? Consultar al asistente" }));
    const assistantDrawer = await screen.findByRole("complementary", { name: "Asistente" });
    expect(screen.queryByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeNull();
    expect(within(assistantDrawer).getByText("¿En qué moneda están los precios?")).toBeInTheDocument();

    // Ask a question inside the drawer and verify API call + reply.
    await userEvent.type(within(assistantDrawer).getByLabelText("Consultar al asistente sobre esta pregunta"), "Solo dice $");
    await userEvent.click(within(assistantDrawer).getByRole("button", { name: "Consultar" }));
    expect(api.askQuestion).toHaveBeenCalledWith("s1", "currency", "Solo dice $", []);
    expect(await within(assistantDrawer).findByText("En listas locales suele ser pesos argentinos.")).toBeInTheDocument();

    // Leaving for the Format view closes the per-question Assistant.
    await userEvent.click(within(navList).getByRole("button", { name: /Formato de salida/ }));
    expect(await screen.findByRole("region", { name: "Columnas del archivo de productos" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Asistente" })).toBeNull();

    // Back on the import, the Assistant opens again.
    await userEvent.click(within(navList).getByRole("button", { name: "Cargar lista" }));
    await userEvent.click(await screen.findByRole("button", { name: "¿Tiene dudas? Consultar al asistente" }));
    expect(await screen.findByRole("complementary", { name: "Asistente" })).toBeInTheDocument();

    // Removing the question reference moves to the assistant that is not tied to it.
    const reopened = screen.getByRole("complementary", { name: "Asistente" });
    await userEvent.click(within(reopened).getByRole("button", { name: "Quitar la referencia y consultar otra cosa" }));
    expect(await screen.findByRole("complementary", { name: "Asistente de Pricor" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Asistente" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "¿Tiene dudas? Consultar al asistente" }));

    // Opening Notes closes Assistant.
    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Asistente" })).toBeNull();
  });
});
