import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiClient, MemoryApiClient, OutputFormatApiClient } from "../api/client";
import { I18nProvider } from "../i18n";
import { ImportWizard } from "./ImportWizard";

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
  };
}

describe("ImportWizard shell (Sereno, Spanish only)", () => {
  beforeEach(() => localStorage.clear());

  it("is Spanish even when the browser stored English, and renders no language toggle", async () => {
    localStorage.setItem("pricor.language", "en");
    render(<I18nProvider><ImportWizard api={fakeApi()} /></I18nProvider>);
    expect(await screen.findByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("es");
    expect(screen.queryByRole("group", { name: /Idioma|Language/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "EN" })).toBeNull();
    expect(screen.queryByRole("button", { name: "ES" })).toBeNull();
    expect(screen.queryByLabelText("Price list file")).toBeNull();
  });

  it("offers the sidebar items, the privacy note, and opens the format and notes drawers", async () => {
    render(<I18nProvider><ImportWizard api={fakeApi()} /></I18nProvider>);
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
    expect(await screen.findByRole("complementary", { name: "Formato de exportación" })).toBeInTheDocument();
    const closeFormat = screen.getByRole("button", { name: "Cerrar formato" });
    expect(closeFormat.textContent).not.toContain("Cerrar");
    await userEvent.click(closeFormat);
    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();
  });

  it("closes the open right drawer when the other drawer is opened", async () => {
    render(<I18nProvider><ImportWizard api={fakeApi()} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    const navList = within(sidebar).getByRole("list");

    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();

    await userEvent.click(within(navList).getByRole("button", { name: /Formato de salida/ }));
    expect(await screen.findByRole("complementary", { name: "Formato de exportación" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeNull();

    await userEvent.click(within(navList).getByRole("button", { name: "Notas" }));
    expect(await screen.findByRole("complementary", { name: /Notas y reglas guardadas/ })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Formato de exportación" })).toBeNull();
  });

  it("collapses and expands the left sidebar into icon-only mode", async () => {
    render(<I18nProvider><ImportWizard api={fakeApi()} /></I18nProvider>);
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
    render(<I18nProvider><ImportWizard api={fakeApi()} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    for (const name of ["Inicio", "Cargar lista"]) {
      await userEvent.click(within(sidebar).getByRole("button", { name }));
      expect(screen.getByLabelText("Archivo de la lista de precios")).toBeInTheDocument();
    }
  });

  it("hides the format and notes items when the server offers neither", async () => {
    const { listMemories: _a, createMemoryNote: _b, rememberSuggestion: _c, editMemory: _d, deleteMemory: _e, getOutputFormat: _f, uploadOutputFormat: _g, confirmOutputFormat: _h, defineOutputFormat: _i, deleteOutputFormat: _j, ...plain } = fakeApi();
    render(<I18nProvider><ImportWizard api={plain} /></I18nProvider>);
    const sidebar = await screen.findByRole("navigation", { name: "Principal" });
    const navList = within(sidebar).getByRole("list");
    expect(within(navList).getAllByRole("button").map((button) => button.textContent)).toEqual(["Inicio", "Cargar lista"]);
  });
});
