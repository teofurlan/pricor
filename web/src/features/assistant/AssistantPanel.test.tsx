import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { AssistantCitation } from "../../shared/api/types";
import { I18nProvider } from "../../shared/i18n";
import { AssistantPanel } from "./AssistantPanel";

function citation(overrides: Partial<AssistantCitation> = {}): AssistantCitation {
  return {
    id: "C1",
    kind: "session_row",
    label: "lista.xlsx · Fila 12",
    detail: "A100 — Tornillo (120.50 ARS)",
    supplier_name: "Acme",
    session_id: "s1",
    file_name: "lista.xlsx",
    sheet_name: "Hoja1",
    row_number: 12,
    supplier_code: "A100",
    plan_version: null,
    memory_id: null,
    ...overrides,
  };
}

describe("AssistantPanel", () => {
  it("shows screen context and triggers onAsk from starter prompts and form submit", async () => {
    const onAsk = vi.fn();
    render(
      <I18nProvider>
        <AssistantPanel
          screen="preview"
          supplierName="Acme"
          fileName="lista.xlsx"
          turns={[]}
          pending={false}
          unavailable={false}
          error={null}
          onAsk={onAsk}
          onClear={vi.fn()}
          onRetryUnavailable={vi.fn()}
        />
      </I18nProvider>,
    );

    expect(screen.getByText("Vista previa · Acme · lista.xlsx")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "¿Por qué se rechazaron filas?" }));
    expect(onAsk).toHaveBeenCalledWith("¿Por qué se rechazaron filas?");

    await userEvent.type(screen.getByLabelText("Consultar al asistente de Pricor"), "  ¿Cuánto cuesta A100?  ");
    await userEvent.click(screen.getByRole("button", { name: "Consultar" }));
    expect(onAsk).toHaveBeenCalledWith("¿Cuánto cuesta A100?");
  });

  it("sends with Enter and adds a line break with Shift+Enter", async () => {
    const onAsk = vi.fn();
    render(
      <I18nProvider>
        <AssistantPanel
          screen="home"
          turns={[]}
          pending={false}
          unavailable={false}
          error={null}
          onAsk={onAsk}
          onClear={vi.fn()}
          onRetryUnavailable={vi.fn()}
        />
      </I18nProvider>,
    );

    const field = screen.getByLabelText("Consultar al asistente de Pricor");
    expect(field.tagName).toBe("TEXTAREA");

    await userEvent.type(field, "Primera{Shift>}{Enter}{/Shift}Segunda");
    expect(field).toHaveValue("Primera\nSegunda");
    expect(onAsk).not.toHaveBeenCalled();

    // Enter that confirms an IME composition must not send.
    fireEvent.keyDown(field, { key: "Enter", isComposing: true });
    expect(onAsk).not.toHaveBeenCalled();

    await userEvent.type(field, "{Enter}");
    expect(onAsk).toHaveBeenCalledWith("Primera\nSegunda");
    expect(field).toHaveValue("");
  });

  it("renders clickable and static verified citations and clears conversation", async () => {
    const onOpenCitation = vi.fn();
    const onClear = vi.fn();
    const rowCite = citation({ id: "C1", kind: "session_row" });
    const historyCite = citation({
      id: "C2",
      kind: "price_record",
      label: "Beta · 2026-02-10 · Fila 4",
      detail: "B10 — Martillo: 250 ARS",
      session_id: "old-session",
    });

    render(
      <I18nProvider>
        <AssistantPanel
          screen="preview"
          turns={[
            { role: "user", text: "¿Cuánto cuesta A100?" },
            { role: "model", text: "A100 cuesta **120.50 ARS**.", citations: [rowCite, historyCite] },
          ]}
          pending={false}
          unavailable={false}
          error={null}
          onAsk={vi.fn()}
          onClear={onClear}
          onRetryUnavailable={vi.fn()}
          canOpenCitation={(item) => item.kind === "session_row"}
          onOpenCitation={onOpenCitation}
        />
      </I18nProvider>,
    );

    const sources = screen.getByRole("complementary", { name: "Fuentes" });
    const rowButton = within(sources).getByRole("button", { name: /Ir a la fuente: lista\.xlsx · Fila 12/ });
    await userEvent.click(rowButton);
    expect(onOpenCitation).toHaveBeenCalledWith(rowCite);

    // Non-navigable historical citation stays visible as plain text, not a dead button.
    expect(within(sources).getByText("Beta · 2026-02-10 · Fila 4")).toBeInTheDocument();
    expect(within(sources).queryByRole("button", { name: /Beta/ })).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Nueva consulta" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("shows a clean unavailable notice directly when no model is available", async () => {
    const onRetryUnavailable = vi.fn();
    render(
      <I18nProvider>
        <AssistantPanel
          screen="home"
          turns={[]}
          pending={false}
          unavailable
          error={null}
          onAsk={vi.fn()}
          onClear={vi.fn()}
          onRetryUnavailable={onRetryUnavailable}
        />
      </I18nProvider>,
    );

    const alert = screen.getByRole("alert");
    expect(within(alert).getByText("Asistente no disponible en este momento")).toBeInTheDocument();
    expect(screen.queryByLabelText("Consultar al asistente de Pricor")).toBeNull();

    await userEvent.click(within(alert).getByRole("button", { name: "Reintentar" }));
    expect(onRetryUnavailable).toHaveBeenCalledTimes(1);
  });
});
