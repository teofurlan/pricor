import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { previewItem, previewPage } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { PreviewTable } from "./PreviewTable";

const page = () => previewPage({
  items: [
    previewItem({ row_number: 3 }),
    previewItem({ row_number: 4, record: { supplier_code: "B2", description: "Tuerca", unit_cost_net: "50.00", currency: "ARS" } }),
  ],
});

describe("PreviewTable calculation tape", () => {
  it("says in plain words that a row can be clicked to inspect its step-by-step calculation", () => {
    renderWithI18n(<PreviewTable page={page()} busy={false} onPage={vi.fn()} />);
    expect(screen.getByText(/Click a row to inspect its step-by-step calculation/)).toBeVisible();
  });

  it("says it in Spanish with usted", () => {
    renderWithI18n(<PreviewTable page={page()} busy={false} onPage={vi.fn()} />, "es");
    expect(screen.getByText(/Haga clic en una fila para ver el detalle del cálculo/)).toBeVisible();
  });

  it("opens the first row on its own and follows the row the user picks", async () => {
    renderWithI18n(<PreviewTable page={page()} busy={false} onPage={vi.fn()} />);
    const tape = screen.getByRole("region", { name: "From file to cost" });
    expect(screen.getByRole("button", { name: "Row 3" })).toHaveAttribute("aria-pressed", "true");
    expect(within(tape).getByText("Tornillo")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Row 4" }));
    expect(within(tape).getByText("Tuerca")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Row 3" })).toHaveAttribute("aria-pressed", "false");
  });
});

describe("PreviewTable Argentine numbers", () => {
  const big = () => previewPage({
    items: [previewItem({ row_number: 3, record: { supplier_code: "A1", description: "Cable", unit_cost_net: "3387.84", currency: "ARS" } })],
    total_items: 1234,
  });

  it("writes costs, the tape and the pager with dots for thousands and commas for decimals in Spanish", () => {
    renderWithI18n(<PreviewTable page={big()} busy={false} onPage={vi.fn()} />, "es");
    const table = screen.getByRole("table");
    expect(within(table).getByText("3.387,84")).toBeInTheDocument();
    expect(within(table).queryByText("3387.84")).not.toBeInTheDocument();
    expect(screen.getByText(/de 1\.234/)).toBeInTheDocument();
  });

  it("keeps the same grouping logic in English", () => {
    renderWithI18n(<PreviewTable page={big()} busy={false} onPage={vi.fn()} />, "en");
    expect(within(screen.getByRole("table")).getByText("3,387.84")).toBeInTheDocument();
  });

  it("labels the column and tape total 'Costo sin IVA' when VAT was stripped, and 'Costo unitario' when kept", async () => {
    const withVatStripped = previewPage({
      items: [previewItem({
        row_number: 3,
        trace: [
          { step: "original", value: "1210.00" },
          { step: "strip_vat", value: "1000.00" },
          { step: "rounding", value: "1000.00" },
        ],
        record: { supplier_code: "A1", description: "Cable", unit_cost_net: "1000.00", currency: "ARS" },
      })],
    });
    const { rerender } = renderWithI18n(<PreviewTable page={withVatStripped} busy={false} onPage={vi.fn()} />, "es");
    expect(within(screen.getByRole("table")).getByRole("columnheader", { name: "Costo sin IVA" })).toBeInTheDocument();
    expect(await within(screen.getByRole("region", { name: "Del archivo al costo" })).findByText("Costo sin IVA")).toBeInTheDocument();

    const withoutVatStripped = previewPage({
      items: [previewItem({
        row_number: 3,
        trace: [
          { step: "original", value: "1210.00" },
          { step: "strip_vat", value: "1210.00" },
          { step: "rounding", value: "1210.00" },
        ],
        record: { supplier_code: "A1", description: "Cable", unit_cost_net: "1210.00", currency: "ARS" },
      })],
    });
    rerender(<PreviewTable page={withoutVatStripped} busy={false} onPage={vi.fn()} />);
    expect(within(screen.getByRole("table")).getByRole("columnheader", { name: "Costo unitario" })).toBeInTheDocument();
    expect(await within(screen.getByRole("region", { name: "Del archivo al costo" })).findByText("Costo unitario")).toBeInTheDocument();
  });
});

describe("PreviewTable search and status filters", () => {
  it("forwards search submission and status filter clicks, and offers Clear filters on empty matches", async () => {
    const onFilter = vi.fn();
    const { rerender } = renderWithI18n(
      <PreviewTable
        page={page()}
        busy={false}
        onPage={vi.fn()}
        filter={{ query: "", status: "all" }}
        onFilter={onFilter}
      />,
      "es",
    );

    const search = screen.getByRole("searchbox", { name: "Buscar filas por código o descripción" });
    await userEvent.type(search, "tuerca{enter}");
    expect(onFilter).toHaveBeenCalledWith({ query: "tuerca", status: "all" });

    await userEvent.click(screen.getByRole("button", { name: "Rechazadas" }));
    expect(onFilter).toHaveBeenLastCalledWith({ query: "tuerca", status: "rejected" });

    rerender(
      <PreviewTable
        page={previewPage({ items: [], total_items: 0 })}
        busy={false}
        onPage={vi.fn()}
        filter={{ query: "tuerca", status: "rejected" }}
        onFilter={onFilter}
      />,
    );
    expect(screen.getByText("Ninguna fila coincide con ese filtro.")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Limpiar filtros" })[0]);
    expect(onFilter).toHaveBeenLastCalledWith({ query: "", status: "all" });
  });
});

describe("PreviewTable contextual error preview and resolution", () => {
  const rejectedReason = "PRECIO: empty value, expected a number";
  const rejectedPage = () =>
    previewPage({
      items: [
        previewItem({
          row_number: 2,
          status: "rejected",
          original: ["", "GRUPO DE PRODUCTOS 01", ""],
          trace: [],
          record: null,
          reasons: [rejectedReason],
        }),
      ],
      total_items: 1,
      totals: {
        data_rows: 10,
        accepted: 7,
        rejected: 3,
        rejected_rows: [
          { row_number: 2, reasons: [rejectedReason] },
          { row_number: 11, reasons: [rejectedReason] },
          { row_number: 48, reasons: [rejectedReason] },
        ],
        reason_counts: { [rejectedReason]: 3 },
        skipped_rows: { empty: 0, total: 0, section: 0, preamble: 0 },
      },
    });

  const sampleContext = {
    row_number: 2,
    headers: ["CODIGO", "DESCRIPCION", "PRECIO"],
    target_columns: [2],
    rows: [
      { row_number: 1, row_class: "preamble", cells: ["CODIGO", "DESCRIPCION", "PRECIO"], is_target: false, ignored: false },
      { row_number: 2, row_class: "data", cells: ["", "GRUPO DE PRODUCTOS 01", ""], is_target: true, ignored: false },
      { row_number: 3, row_class: "data", cells: ["A-1", "Tornillo", "1210.00"], is_target: false, ignored: false },
    ],
  };

  it("loads the ±2-row file context and triggers batch ignore or cell edit", async () => {
    const onLoadRowContext = vi.fn().mockResolvedValue(sampleContext);
    const onResolveRows = vi.fn().mockResolvedValue({
      affected: 3,
      ignored_count: 3,
      override_count: 0,
      totals: rejectedPage().totals,
    });

    renderWithI18n(
      <PreviewTable
        page={rejectedPage()}
        busy={false}
        onPage={vi.fn()}
        onLoadRowContext={onLoadRowContext}
        onResolveRows={onResolveRows}
      />,
      "es",
    );

    expect(onLoadRowContext).toHaveBeenCalledWith(2);
    const ctxRegion = await screen.findByRole("region", { name: "Vista del archivo (±2 filas)" });
    expect(within(ctxRegion).getByText("GRUPO DE PRODUCTOS 01")).toBeInTheDocument();
    expect(within(ctxRegion).getByText("Tornillo")).toBeInTheDocument();
    expect(screen.getByText("Este error aparece en 3 filas.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Ignorar las 3 filas con este error" }));
    expect(onResolveRows).toHaveBeenCalledWith({
      action: "ignore_by_reason",
      reason: rejectedReason,
    });

    const input = screen.getByLabelText("Corregir «PRECIO»");
    await userEvent.type(input, "500,00");
    await userEvent.click(screen.getByRole("button", { name: "Aplicar en esta fila" }));
    expect(onResolveRows).toHaveBeenCalledWith({
      action: "edit_cell",
      row_number: 2,
      column_index: 2,
      value: "500,00",
    });
  });

  it("shows the rejection reason in Spanish while the batch action still carries the raw reason", async () => {
    const onResolveRows = vi.fn().mockResolvedValue({ affected: 3, ignored_count: 3, override_count: 0, totals: rejectedPage().totals });
    const { container } = renderWithI18n(
      <PreviewTable page={rejectedPage()} busy={false} onPage={vi.fn()} onLoadRowContext={vi.fn().mockResolvedValue(sampleContext)} onResolveRows={onResolveRows} />,
      "es",
    );
    await screen.findByRole("region", { name: "Vista del archivo (±2 filas)" });
    expect(container).toHaveTextContent("PRECIO: valor vacío; se esperaba un número");
    expect(container).not.toHaveTextContent("empty value");
    await userEvent.click(screen.getByRole("button", { name: "Ignorar las 3 filas con este error" }));
    expect(onResolveRows).toHaveBeenCalledWith({ action: "ignore_by_reason", reason: rejectedReason });
  });

  it("does not show the English error when the file context cannot be loaded", async () => {
    const { container } = renderWithI18n(
      <PreviewTable page={rejectedPage()} busy={false} onPage={vi.fn()} onLoadRowContext={vi.fn().mockRejectedValue(new Error("Failed to fetch"))} onResolveRows={vi.fn()} />,
      "es",
    );
    expect(await screen.findByText(/No se pudo cargar la vista del archivo: Ocurrió un error inesperado/)).toBeInTheDocument();
    expect(container).not.toHaveTextContent("Failed to fetch");
  });

  it("does not show the English error when resolving rows fails", async () => {
    const onResolveRows = vi.fn().mockRejectedValue(new Error("Failed to fetch"));
    const { container } = renderWithI18n(
      <PreviewTable page={rejectedPage()} busy={false} onPage={vi.fn()} onLoadRowContext={vi.fn().mockResolvedValue(sampleContext)} onResolveRows={onResolveRows} />,
      "es",
    );
    await userEvent.click(await screen.findByRole("button", { name: "Ignorar las 3 filas con este error" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ocurrió un error inesperado");
    expect(container).not.toHaveTextContent("Failed to fetch");
  });

  it("hides resolution actions when readOnly is true", async () => {
    const onLoadRowContext = vi.fn().mockResolvedValue(sampleContext);
    renderWithI18n(
      <PreviewTable
        page={rejectedPage()}
        busy={false}
        onPage={vi.fn()}
        readOnly
        onLoadRowContext={onLoadRowContext}
        onResolveRows={vi.fn()}
      />,
      "es",
    );

    await screen.findByRole("region", { name: "Vista del archivo (±2 filas)" });
    expect(screen.queryByRole("button", { name: /Ignorar/ })).toBeNull();
    expect(screen.queryByLabelText(/Corregir/)).toBeNull();
  });

  it("cancels a pending debounced search when filter changes externally", () => {
    vi.useFakeTimers();
    try {
      const onFilter = vi.fn();
      const { rerender } = renderWithI18n(
        <PreviewTable
          page={page()}
          busy={false}
          onPage={vi.fn()}
          filter={{ query: "", status: "all" }}
          onFilter={onFilter}
        />,
        "es",
      );

      const search = screen.getByRole("searchbox", { name: "Buscar filas por código o descripción" });
      fireEvent.change(search, { target: { value: "tor" } });
      // External filter change (e.g. from an assistant citation) arrives before the 200ms debounce fires.
      rerender(
        <PreviewTable
          page={page()}
          busy={false}
          onPage={vi.fn()}
          filter={{ query: "", status: "rejected" }}
          onFilter={onFilter}
        />,
      );

      act(() => {
        vi.advanceTimersByTime(300);
      });
      expect(onFilter).not.toHaveBeenCalled();
      expect(search).toHaveValue("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("consumes focusTarget only when pageIdentity matches session and filter", () => {
    const onFocusRowConsumed = vi.fn();
    const target = {
      sessionId: "hist-9",
      filter: { query: "B2", status: "all" as const },
      rowNumber: 4,
    };

    const { rerender } = renderWithI18n(
      <PreviewTable
        page={page()}
        busy={true}
        onPage={vi.fn()}
        pageIdentity={{ sessionId: "old-session", filter: { query: "", status: "all" } }}
        focusTarget={target}
        onFocusRowConsumed={onFocusRowConsumed}
      />,
      "es",
    );

    // Stale page from old session also contains row 4, but focus must NOT be consumed yet.
    expect(onFocusRowConsumed).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Fila 3" })).toHaveAttribute("aria-pressed", "true");

    // Once the matching session + filter page arrives, row 4 is selected and focus is consumed.
    rerender(
      <PreviewTable
        page={page()}
        busy={false}
        onPage={vi.fn()}
        pageIdentity={{ sessionId: "hist-9", filter: { query: "B2", status: "all" } }}
        focusTarget={target}
        onFocusRowConsumed={onFocusRowConsumed}
      />,
    );

    expect(onFocusRowConsumed).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Fila 4" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("PreviewTable", () => {
  it("shows the file row in the journal, with original cells, every step and final cost on the selected tape", async () => {
    renderWithI18n(<PreviewTable page={previewPage()} busy={false} onPage={vi.fn()} />);
    const row = screen.getByRole("button", { name: "Row 3" }).closest("tr")!;
    expect(within(row).queryByText("In your file")).toBeNull();
    const tape = screen.getByRole("region", { name: "From file to cost" });
    await userEvent.click(within(tape).getByText("In your file"));
    expect(within(tape).getByText("A1, Tornillo, 1.210,00, 21%")).toBeVisible();
    expect(await within(tape).findByText("VAT removed")).toBeInTheDocument();
    expect(
      await within(tape).findByText((_, el) => Boolean(el?.classList.contains("trace__value") && el?.textContent === "1,000.00 ARS")),
    ).toBeInTheDocument();
  });

  it("shows a rejected row with its file row number and reasons instead of a cost", () => {
    const rejected = previewItem({
      row_number: 8,
      status: "rejected",
      original: ["A6", "Brida", "abc", "21%"],
      trace: [],
      record: null,
      reasons: ["cost: cannot parse 'abc' as a number"],
    });
    renderWithI18n(<PreviewTable page={previewPage({ items: [rejected] })} busy={false} onPage={vi.fn()} />);
    const row = screen.getByRole("button", { name: "Row 8" }).closest("tr")!;
    expect(row).toHaveClass("row--rejected");
    expect(within(row).getByText("cost: cannot parse 'abc' as a number")).toBeInTheDocument();
    expect(within(row).getByText("Rejected")).toBeInTheDocument();
  });

  it("pages through the rows and says where the user is", async () => {
    const onPage = vi.fn();
    const page = previewPage({ offset: 0, limit: 1, total_items: 3 });
    renderWithI18n(<PreviewTable page={page} busy={false} onPage={onPage} />);
    expect(screen.getByText("Rows 1–1 of 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onPage).toHaveBeenCalledWith(1);
  });
});
