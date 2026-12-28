import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { column } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { ColumnsTable } from "./ColumnsTable";

const quantityDiscount = column({
  index: 1,
  header: "DTO_X_CANT",
  role: null,
  decided_by: null,
  score: 0.9,
  rationale: "quantity discount: english text from the server",
  samples: ["10% x 10 UN"],
  quantity_discount: true,
  proposals: [{ stage: "heuristics", role: "ignore", score: 0.9, rationale: "quantity discount" }],
});

describe("ColumnsTable quantity discounts", () => {
  it("explains in Spanish why the column is not applied and suggests ignoring it", () => {
    renderWithI18n(<ColumnsTable columns={[quantityDiscount]} issues={[]} busy={false} onConfirm={vi.fn()} />, "es");
    const row = screen.getByRole("row", { name: /DTO_X_CANT/ });
    expect(
      within(row).getByText("Descuento por cantidad: depende de cuánto se compre, no se aplica al costo unitario"),
    ).toBeInTheDocument();
    expect(within(row).getByText("Falta tu confirmación")).toBeInTheDocument();
  });

  it("explains it in English and accepting the suggestion assigns ignore", async () => {
    const onConfirm = vi.fn();
    renderWithI18n(<ColumnsTable columns={[quantityDiscount]} issues={[]} busy={false} onConfirm={onConfirm} />);
    const row = screen.getByRole("row", { name: /DTO_X_CANT/ });
    expect(
      within(row).getByText("Quantity discount: it depends on how much is bought, so it is not applied to the unit cost"),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "✓ Accept all suggestions" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    expect(onConfirm).toHaveBeenCalledWith({ 1: "ignore" });
  });

  it("shows no such note on an ordinary column", () => {
    renderWithI18n(<ColumnsTable columns={[column()]} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.queryByText(/Quantity discount/)).not.toBeInTheDocument();
  });
});

describe("ColumnsTable completeness", () => {
  const sparse = column({ index: 0, header: "CODIGO", role: null, decided_by: null, empty_rows: 2043, data_rows: 3439 });

  it("says in Spanish how many rows are empty, with thousands separators", () => {
    renderWithI18n(<ColumnsTable columns={[sparse]} issues={[]} busy={false} onConfirm={vi.fn()} />, "es");
    expect(within(screen.getByRole("row", { name: /CODIGO/ })).getByText("Vacía en 2.043 de 3.439 filas")).toBeInTheDocument();
  });

  it("says it in English", () => {
    renderWithI18n(<ColumnsTable columns={[sparse]} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.getByText("Empty in 2,043 of 3,439 rows")).toBeInTheDocument();
  });

  it("stays silent below 5% of the rows", () => {
    const nearlyFull = column({ empty_rows: 4, data_rows: 100 });
    renderWithI18n(<ColumnsTable columns={[nearlyFull]} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.queryByText(/Empty in/)).not.toBeInTheDocument();
  });
});

describe("ColumnsTable duplicate roles", () => {
  const codigo = column({ index: 0, header: "CODIGO", role: "code" });
  const provider = column({ index: 1, header: "COD_PROV", role: null, decided_by: null, proposals: [{ stage: "heuristics", role: "code", score: 0.9, rationale: "x" }] });

  it("marks both rows when the user assigns a unique role twice", async () => {
    renderWithI18n(<ColumnsTable columns={[codigo, provider]} issues={[]} busy={false} onConfirm={vi.fn()} />, "es");
    expect(screen.queryByText(/Otra columna también es/)).not.toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("row", { name: /COD_PROV/ })).getByRole("button", { name: /Aceptar/ }));
    expect(screen.getAllByText("Otra columna también es Código de producto")).toHaveLength(2);
  });

  it("does not warn about a role that may repeat", () => {
    const a = column({ index: 0, header: "A", role: "ignore" });
    const b = column({ index: 1, header: "B", role: "ignore" });
    renderWithI18n(<ColumnsTable columns={[a, b]} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.queryByText(/is also/)).not.toBeInTheDocument();
  });

  it("accept all never creates a duplicate: the colliding suggestion is left for the user", async () => {
    const onConfirm = vi.fn();
    const other = column({ index: 2, header: "DESC", role: null, decided_by: null, proposals: [{ stage: "heuristics", role: "description", score: 0.9, rationale: "x" }] });
    renderWithI18n(<ColumnsTable columns={[codigo, provider, other]} issues={[]} busy={false} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole("button", { name: "✓ Accept all suggestions" }));
    expect(screen.queryByText(/Another column is also/)).not.toBeInTheDocument();
    expect(screen.getByText("1 still needs your choice.")).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("row", { name: /COD_PROV/ })).getByRole("button", { name: /Ignore/ }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    expect(onConfirm).toHaveBeenCalledWith({ 1: "ignore", 2: "description" });
  });

  it("accept all picks the best-scored of two colliding suggestions", async () => {
    const onConfirm = vi.fn();
    const weak = column({ index: 0, header: "ALFA", role: null, decided_by: null, proposals: [{ stage: "heuristics", role: "code", score: 0.6, rationale: "x" }] });
    const strong = column({ index: 1, header: "BETA", role: null, decided_by: null, proposals: [{ stage: "heuristics", role: "code", score: 0.9, rationale: "x" }] });
    renderWithI18n(<ColumnsTable columns={[weak, strong]} issues={[]} busy={false} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole("button", { name: "✓ Accept all suggestions" }));
    await userEvent.click(within(screen.getByRole("row", { name: /ALFA/ })).getByRole("button", { name: /Ignore/ }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    expect(onConfirm).toHaveBeenCalledWith({ 0: "ignore", 1: "code" });
  });

  it("offers the suggested retail price as an optional role in English and Spanish", async () => {
    const onConfirm = vi.fn();
    const pvp = column({ index: 0, header: "PVP", role: "ignore" });
    const { unmount } = renderWithI18n(<ColumnsTable columns={[pvp]} issues={[]} busy={false} onConfirm={onConfirm} />, "es");
    const optional = screen.getByRole("group", { name: "Opcionales" });
    expect(within(optional).getByRole("option", { name: "Precio de venta sugerido" })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox"), "retail_price");
    await userEvent.click(screen.getByRole("button", { name: "Confirmar columnas" }));
    expect(onConfirm).toHaveBeenCalledWith({ 0: "retail_price" });
    unmount();

    renderWithI18n(<ColumnsTable columns={[pvp]} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.getByRole("option", { name: "Suggested retail price" })).toBeInTheDocument();
  });

  it("warns when two columns carry the suggested retail price", () => {
    const columns = [
      column({ index: 0, header: "PVP", role: "retail_price" }),
      column({ index: 1, header: "Precio venta", role: "retail_price" }),
    ];
    renderWithI18n(<ColumnsTable columns={columns} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.getAllByText("Another column is also Suggested retail price")).toHaveLength(2);
  });

  it("offers unit_price as an optional role and renders its suggestion in English and Spanish", async () => {
    const onConfirm = vi.fn();
    const prUnit = column({
      index: 0,
      header: "PR. UNIT",
      role: null,
      decided_by: null,
      proposals: [{ stage: "heuristics", role: "unit_price", score: 0.95, rationale: "unit price" }],
    });
    const { unmount } = renderWithI18n(<ColumnsTable columns={[prUnit]} issues={[]} busy={false} onConfirm={onConfirm} />, "es");
    const esRow = screen.getByRole("row", { name: /PR\. UNIT/ });
    expect(within(esRow).getByText("Precio unitario", { selector: ".suggestion__label" })).toBeInTheDocument();
    expect(within(esRow).getByRole("option", { name: /Precio unitario/ })).toBeInTheDocument();
    await userEvent.click(within(esRow).getByRole("button", { name: /Aceptar/ }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar columnas" }));
    expect(onConfirm).toHaveBeenCalledWith({ 0: "unit_price" });
    unmount();

    renderWithI18n(<ColumnsTable columns={[prUnit]} issues={[]} busy={false} onConfirm={vi.fn()} />);
    const enRow = screen.getByRole("row", { name: /PR\. UNIT/ });
    expect(within(enRow).getByText("Unit price", { selector: ".suggestion__label" })).toBeInTheDocument();
    expect(within(enRow).getByRole("option", { name: /Unit price/ })).toBeInTheDocument();
  });
});

describe("ColumnsTable issues", () => {
  it("explains a column issue in Spanish", () => {
    renderWithI18n(<ColumnsTable columns={[column()]} issues={["no column was identified as the cost price"]} busy={false} onConfirm={vi.fn()} />, "es");
    expect(screen.getByText("ninguna columna se identificó como el precio de costo")).toBeInTheDocument();
  });
});

describe("ColumnsTable", () => {
  const columns = [
    column({ index: 0, header: "Codigo", role: "code", decided_by: "heuristics", score: 0.95, rationale: "heuristics: code (0.95)", samples: ["A1", "A2"], proposals: [{ stage: "heuristics", role: "code", score: 0.95, rationale: "code rule" }] }),
    column({ index: 1, header: "Precio", role: "cost_price", decided_by: "gemma", score: 0.7, rationale: "looks like a price", proposals: [{ stage: "gemma", role: "cost_price", score: 0.7, rationale: "price suggestion" }] }),
    column({ index: 2, header: "Misterio", role: null, decided_by: null, score: 0.2, samples: ["x"] }),
  ];

  it("shows Status column with plain language values instead of Decided by", () => {
    renderWithI18n(<ColumnsTable columns={columns} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.getByRole("columnheader", { name: "Status" })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Decided by" })).not.toBeInTheDocument();

    const rowCodigo = screen.getByRole("row", { name: /Codigo/ });
    expect(within(rowCodigo).getByText("✓ Automatically detected")).toBeInTheDocument();

    const rowMisterio = screen.getByRole("row", { name: /Misterio/ });
    expect(within(rowMisterio).getByText("Needs your confirmation")).toBeInTheDocument();
    expect(within(rowMisterio).queryByText("Needs your choice")).not.toBeInTheDocument();
  });

  it("renders 5-segment confidence meter, matching role label, and accessible label without raw score", () => {
    const colsWithProposals = [
      column({
        index: 0,
        header: "codart",
        role: "code",
        decided_by: "laya",
        score: 0.98,
        rationale: "laya: code (0.98)",
        proposals: [
          { stage: "laya", role: "code", score: 0.98, rationale: "laya: code (0.98)" },
          { stage: "gemma", role: "code", score: 0.65, rationale: "gemma: code (~0.65)" },
        ],
      }),
    ];
    renderWithI18n(<ColumnsTable columns={colsWithProposals} issues={[]} busy={false} onConfirm={vi.fn()} />);
    const row = screen.getByRole("row", { name: /codart/ });

    // Suggestion header
    expect(screen.getByRole("columnheader", { name: "Suggestion" })).toBeInTheDocument();

    // Suggested role uses role.* label: "Product code" (not raw "CODE")
    const suggestionCell = row.querySelector(".cell--suggestion") as HTMLElement;
    expect(within(suggestionCell).getByText("Product code")).toBeInTheDocument();

    // No raw .98 text
    expect(within(row).queryByText(".98")).not.toBeInTheDocument();
    expect(within(row).queryByText("0.98")).not.toBeInTheDocument();

    // 5-segment meter with sage level class
    const meter = within(row).getByRole("meter");
    expect(meter).toHaveAttribute("aria-label", "Automatic suggestion, high confidence (98 %)");
    const segments = meter.querySelectorAll(".meter__seg");
    expect(segments).toHaveLength(5);
    const filled = meter.querySelectorAll(".meter__seg--filled");
    expect(filled).toHaveLength(5); // round(0.98 * 5) = 5
    expect(meter).toHaveClass("meter--sage");
  });

  it("renders 5-segment confidence meter with right filled count and level class per color", () => {
    const testColumns = [
      column({
        index: 0,
        header: "col_high",
        role: "code",
        score: 0.98,
        proposals: [{ stage: "laya", role: "code", score: 0.98, rationale: "" }],
      }),
      column({
        index: 1,
        header: "col_mid",
        role: "description",
        score: 0.55,
        proposals: [{ stage: "heuristics", role: "description", score: 0.55, rationale: "" }],
      }),
      column({
        index: 2,
        header: "col_low",
        role: "barcode",
        score: 0.1,
        proposals: [{ stage: "gemma", role: "barcode", score: 0.1, rationale: "" }],
      }),
    ];
    renderWithI18n(<ColumnsTable columns={testColumns} issues={[]} busy={false} onConfirm={vi.fn()} />);

    // Row 0: 0.98 -> 5 segments filled, sage level
    const row0 = screen.getByRole("row", { name: /col_high/ });
    const meter0 = within(row0).getByRole("meter");
    expect(meter0).toHaveAttribute("aria-label", "Automatic suggestion, high confidence (98 %)");
    expect(meter0.querySelectorAll(".meter__seg")).toHaveLength(5);
    expect(meter0.querySelectorAll(".meter__seg--filled")).toHaveLength(5);
    expect(meter0).toHaveClass("meter--sage");

    // Row 1: 0.55 -> 3 segments filled, ochre level
    const row1 = screen.getByRole("row", { name: /col_mid/ });
    const meter1 = within(row1).getByRole("meter");
    expect(meter1.querySelectorAll(".meter__seg")).toHaveLength(5);
    expect(meter1.querySelectorAll(".meter__seg--filled")).toHaveLength(3);
    expect(meter1).toHaveClass("meter--ochre");

    // Row 2: 0.1 -> at least 1 filled segment, brick level
    const row2 = screen.getByRole("row", { name: /col_low/ });
    const meter2 = within(row2).getByRole("meter");
    expect(meter2.querySelectorAll(".meter__seg")).toHaveLength(5);
    expect(meter2.querySelectorAll(".meter__seg--filled")).toHaveLength(1);
    expect(meter2).toHaveClass("meter--brick");
  });

  it("enforces row action key visibility rules (normal suggestion, ignore suggestion, no suggestion)", async () => {
    const testCols = [
      column({ index: 0, header: "ColA", role: null, decided_by: null, proposals: [{ stage: "laya", role: "code", score: 0.8, rationale: "" }] }),
      column({ index: 1, header: "ColB", role: null, decided_by: null, proposals: [{ stage: "heuristics", role: "ignore", score: 0.9, rationale: "" }] }),
      column({ index: 2, header: "ColC", role: null, decided_by: null, proposals: [] }),
    ];
    renderWithI18n(<ColumnsTable columns={testCols} issues={[]} busy={false} onConfirm={vi.fn()} />);

    // Row 0 (suggestion is "code", not "ignore"): [✓ Accept], [⊘ Ignore], [Change ▾]
    const row0 = screen.getByRole("row", { name: /ColA/ });
    expect(within(row0).getByRole("button", { name: /Accept/i })).toBeInTheDocument();
    expect(within(row0).getByRole("button", { name: /Ignore/i })).toBeInTheDocument();
    expect(within(row0).getByRole("combobox", { name: /Change role/i })).toBeInTheDocument();

    // Row 1 (suggestion is "ignore"): only [✓ Accept] and [Change ▾], NO duplicate Ignore button
    const row1 = screen.getByRole("row", { name: /ColB/ });
    expect(within(row1).getByRole("button", { name: /Accept/i })).toBeInTheDocument();
    expect(within(row1).queryByRole("button", { name: /Ignore/i })).not.toBeInTheDocument();
    expect(within(row1).getByRole("combobox", { name: /Change role/i })).toBeInTheDocument();

    // Row 2 (no suggestion): [⊘ Ignore] and [Change ▾], NO Accept button
    const row2 = screen.getByRole("row", { name: /ColC/ });
    expect(within(row2).queryByRole("button", { name: /Accept/i })).not.toBeInTheDocument();
    expect(within(row2).getByRole("button", { name: /Ignore/i })).toBeInTheDocument();
    expect(within(row2).getByRole("combobox", { name: /Change role/i })).toBeInTheDocument();
  });

  it("names each role picker after its column, so a screen reader can tell them apart", () => {
    const cols = [
      column({ index: 0, header: "CODIGO", role: null, decided_by: null }),
      column({ index: 1, header: "COD_PROV", role: null, decided_by: null }),
    ];
    renderWithI18n(<ColumnsTable columns={cols} issues={[]} busy={false} onConfirm={vi.fn()} />, "es");

    expect(screen.getByRole("combobox", { name: "Cambiar rol de CODIGO" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Cambiar rol de COD_PROV" })).toBeInTheDocument();
  });

  it("keeps Accept and Ignore next to the role picker, which never replaces them", async () => {
    const cols = [
      column({ index: 0, header: "ColA", role: null, decided_by: null, proposals: [{ stage: "laya", role: "code", score: 0.8, rationale: "" }] }),
    ];
    renderWithI18n(<ColumnsTable columns={cols} issues={[]} busy={false} onConfirm={vi.fn()} />);
    const row = screen.getByRole("row", { name: /ColA/ });
    const picker = within(row).getByRole("combobox", { name: /Change role/i });

    // Opening the picker is not a mode: the row keys stay, and Accept still works.
    await userEvent.click(picker);
    expect(within(row).getByRole("button", { name: /Accept/i })).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: /Ignore/i })).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: /Accept/i }));
    expect(within(row).getByText("✓ Confirmed by you")).toBeInTheDocument();
    expect(row.querySelector(".role-decision__value")).toHaveTextContent("Product code");
  });

  it("offers the role picker on columns the model already decided", async () => {
    const onConfirm = vi.fn();
    const cols = [column({ index: 0, header: "ColA", role: "code", decided_by: "heuristics" })];
    renderWithI18n(<ColumnsTable columns={cols} issues={[]} busy={false} onConfirm={onConfirm} />);
    const row = screen.getByRole("row", { name: /ColA/ });
    await userEvent.selectOptions(within(row).getByRole("combobox", { name: /Change role/i }), "barcode");
    expect(within(row).getByText("Barcode")).toBeInTheDocument();
    // The picker stays available to change the role again.
    expect(within(row).getByRole("combobox", { name: /Change role/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    expect(onConfirm).toHaveBeenCalledWith({ 0: "barcode" });
  });

  it("shows correct singular remaining count for columns in English and Spanish", () => {
    const cols = [
      column({ index: 0, header: "ColA", role: null, decided_by: null }),
    ];
    const { rerender } = renderWithI18n(
      <ColumnsTable columns={cols} issues={[]} busy={false} onConfirm={vi.fn()} />,
      "en",
    );
    expect(screen.getByText("1 still needs your choice.")).toBeInTheDocument();

    rerender(
      <ColumnsTable columns={cols} issues={[]} busy={false} onConfirm={vi.fn()} />,
      "es",
    );
    expect(screen.getByText("Falta 1 por elegir.")).toBeInTheDocument();
  });

  it("allows picking a role, shows chosen role with Back to suggestion, and Back to suggestion clears choice", async () => {
    renderWithI18n(<ColumnsTable columns={columns} issues={[]} busy={false} onConfirm={vi.fn()} />);
    const row = screen.getByRole("row", { name: /Misterio/ });

    const select = within(row).getByRole("combobox", { name: /Change role/i });

    // Choose Barcode
    await userEvent.selectOptions(select, "barcode");

    // Status updates to Confirmed by you
    expect(within(row).getByText("✓ Confirmed by you")).toBeInTheDocument();

    // Row shows chosen role and [↺ Back to suggestion]
    expect(within(row).getByText("Barcode")).toBeInTheDocument();
    const backBtn = within(row).getByRole("button", { name: /Back to suggestion/i });
    expect(backBtn).toBeInTheDocument();

    // Clicking Back to suggestion unsets choice
    await userEvent.click(backBtn);
    expect(within(row).getByText("Needs your confirmation")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: /Back to suggestion/i })).not.toBeInTheDocument();
  });

  it("accepts all pending suggestions with Accept all suggestions key", async () => {
    const onConfirm = vi.fn();
    const cols = [
      column({ index: 0, header: "Col1", role: null, decided_by: null, proposals: [{ stage: "laya", role: "code", score: 0.9, rationale: "" }] }),
      column({ index: 1, header: "Col2", role: null, decided_by: null, proposals: [{ stage: "gemma", role: "cost_price", score: 0.8, rationale: "" }] }),
    ];
    renderWithI18n(<ColumnsTable columns={cols} issues={[]} busy={false} onConfirm={onConfirm} />);

    const confirmBtn = screen.getByRole("button", { name: "Confirm columns" });
    expect(confirmBtn).toBeDisabled();

    // Click Accept all suggestions
    const acceptAll = screen.getByRole("button", { name: /Accept all suggestions/i });
    await userEvent.click(acceptAll);

    // Both rows are now confirmed
    expect(confirmBtn).toBeEnabled();
    await userEvent.click(confirmBtn);
    expect(onConfirm).toHaveBeenCalledWith({ 0: "code", 1: "cost_price" });
  });

  it("lists role issues from the server", () => {
    renderWithI18n(
      <ColumnsTable columns={columns.slice(0, 1)} issues={["no column is marked as the cost"]} busy={false} onConfirm={vi.fn()} />,
    );
    expect(screen.getByText("no column is marked as the cost")).toBeInTheDocument();
  });

  it("animates the confirm key while the models work on the confirmed columns", async () => {
    const { rerender } = renderWithI18n(<ColumnsTable columns={columns.slice(0, 2)} issues={[]} busy={false} onConfirm={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    rerender(<ColumnsTable columns={columns.slice(0, 2)} issues={[]} busy onConfirm={vi.fn()} />);
    const confirm = screen.getByRole("button", { name: "Confirm columns" });
    expect(confirm).toHaveAttribute("aria-busy", "true");
    expect(confirm.querySelector(".tape-loader")).toBeInTheDocument();
    rerender(<ColumnsTable columns={columns.slice(0, 2)} issues={[]} busy={false} onConfirm={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Confirm columns" })).not.toHaveAttribute("aria-busy");
  });

  it("sends only the corrections, so confirming untouched columns changes nothing", async () => {
    const onConfirm = vi.fn();
    renderWithI18n(<ColumnsTable columns={columns.slice(0, 2)} issues={[]} busy={false} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    expect(onConfirm).toHaveBeenCalledWith({});
  });

  it("renders live preview of first 5 rows below the table, updating live and hiding ignored columns", async () => {
    const sampleData = {
      header: ["Codigo", "Descripcion", "Costo", "Relleno"],
      rows: [
        ["A1", "Tornillo", "1210.00", "xxx"],
        ["A2", "Tuerca", "968.00", "yyy"],
        ["A3", "Arandela", "121.00", "zzz"],
        ["A4", "Clavo", "60.50", "aaa"],
        ["A5", "Taco", "1815.00", "bbb"],
      ],
    };
    const testColumns = [
      column({ index: 0, header: "Codigo", role: "code", decided_by: "heuristics" }),
      column({ index: 1, header: "Descripcion", role: null, decided_by: null }), // undecided
      column({ index: 2, header: "Costo", role: "cost_price", decided_by: "heuristics" }),
      column({ index: 3, header: "Relleno", role: "ignore", decided_by: "user" }), // ignored
    ];

    renderWithI18n(
      <ColumnsTable
        columns={testColumns}
        issues={[]}
        busy={false}
        onConfirm={vi.fn()}
        sample={sampleData}
      />,
    );

    // Section title
    expect(screen.getByRole("heading", { name: "Preview: first 5 rows" })).toBeInTheDocument();

    const previewTable = screen.getByTestId("sample-preview-table");
    expect(previewTable).toBeInTheDocument();

    // Column 0 is "code" -> header shows "Product code"
    expect(within(previewTable).getByText("Product code")).toBeInTheDocument();

    // Column 1 is undecided -> header shows original header "Descripcion" with muted ink
    const undecidedTh = within(previewTable).getByText("Descripcion");
    expect(undecidedTh).toHaveClass("preview-th--muted");

    // Column 2 is "cost_price" -> header shows "Cost price"
    expect(within(previewTable).getByText("Cost price")).toBeInTheDocument();

    // Column 3 is "ignore" -> hidden from preview
    expect(within(previewTable).queryByText("Relleno")).not.toBeInTheDocument();
    expect(within(previewTable).queryByText("xxx")).not.toBeInTheDocument();

    // Check data row contents
    expect(within(previewTable).getByText("A1")).toBeInTheDocument();
    expect(within(previewTable).getByText("Tornillo")).toBeInTheDocument();
    expect(within(previewTable).getByText("1210.00")).toBeInTheDocument();
    expect(within(previewTable).getByText("A5")).toBeInTheDocument();

    // Update live before saving: pick Description for Column 1
    const rowDesc = within(document.querySelector(".table--columns") as HTMLElement).getByRole("row", { name: /Descripcion/ });
    await userEvent.selectOptions(within(rowDesc).getByRole("combobox", { name: /Change role/i }), "description");

    // Header in preview table updates live to "Description" and loses muted ink
    expect(within(previewTable).getByText("Description")).not.toHaveClass("preview-th--muted");
  });
});
