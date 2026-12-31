import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { OutputFormat } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { OutputFormatPanel } from "./OutputFormatPanel";

const fields = ["supplier_code", "description", "unit_cost_net", "currency", "source_row"];

function format(overrides: Partial<OutputFormat> = {}): OutputFormat {
  return {
    name: "mi-sistema.xlsx",
    state: "proposed",
    fields,
    columns: [
      { index: 0, name: "Código", samples: ["A1", "B2"], proposal: { source: "field:supplier_code", proposed_by: "gemma", confidence: 0.92 }, source: null },
      { index: 1, name: "Stock", samples: ["4"], proposal: { source: "empty", proposed_by: "heuristics", confidence: 0.5 }, source: null },
      { index: 2, name: "Moneda", samples: [], proposal: { source: "constant:ARS", proposed_by: "gemma", confidence: 0.7 }, source: null },
    ],
    ...overrides,
  };
}

const confirmed = () => format({
  state: "confirmed",
  columns: format().columns.map((column) => ({ ...column, source: column.proposal.source })),
});

function renderPanel(overrides: Partial<React.ComponentProps<typeof OutputFormatPanel>> = {}) {
  const props: React.ComponentProps<typeof OutputFormatPanel> = {
    format: null,
    loading: false,
    busy: false,
    error: null,
    fields,
    onUpload: vi.fn(),
    onSave: vi.fn(),
    onRemove: vi.fn(),
    onSavePricing: vi.fn(),
    ...overrides,
  };
  renderWithI18n(<OutputFormatPanel {...props} />);
  return props;
}

const withPricing = (markup: string | null, roundUp: 1 | 10 | 50 | 100 | null = null, base: OutputFormat = confirmed(), vat: string | null = null): OutputFormat => ({
  ...base,
  pricing: { markup_percent: markup, round_up_to: roundUp, vat_percent: vat },
  selling_price_source: "field:selling_price",
});
const sellingPrice = (name: string) => within(screen.getByRole("combobox", { name })).queryByRole("option", { name: /^Selling price(?! currency)/ });
const sellingPriceCurrency = (name: string) => within(screen.getByRole("combobox", { name })).queryByRole("option", { name: "Selling price currency" });

/** The column rows, without the header row. */
const rows = () => screen.getAllByRole("row").slice(1);
const mismatching = (): OutputFormat => format({ fit: { matched: 1, total: 3, unmatched: ["Stock", "Moneda"], mismatch: true } });

describe("OutputFormatPanel", () => {
  const order = () => screen.getAllByRole("textbox", { name: /^Name of column/ }).map((input) => (input as HTMLInputElement).value);

  it("moves a column with the keyboard through its handle and announces it", async () => {
    const props = renderPanel({ format: confirmed() });
    screen.getByRole("button", { name: "Reorder Moneda" }).focus();
    await userEvent.keyboard("{Enter}{ArrowUp}{ArrowUp}");
    expect(order()).toEqual(["Moneda", "Código", "Stock"]);
    expect(screen.getByText("Moneda moved to position 1 of 3.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reorder Moneda" })).toHaveFocus();
    await userEvent.keyboard(" ");
    expect(screen.getByText("Moneda dropped at position 1 of 3.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    expect(vi.mocked(props.onSave).mock.calls[0][0].columns?.map((column) => column.name)).toEqual(["Moneda", "Código", "Stock"]);
  });

  it("puts a picked-up column back on Escape", async () => {
    renderPanel({ format: confirmed() });
    screen.getByRole("button", { name: "Reorder Código" }).focus();
    await userEvent.keyboard("{Enter}{ArrowDown}{Escape}");
    expect(order()).toEqual(["Código", "Stock", "Moneda"]);
    expect(screen.getByRole("button", { name: "Reorder Código" })).toHaveAttribute("aria-pressed", "false");
  });

  it("moves a column as the pointer drags its handle past the others", () => {
    renderPanel({ format: confirmed() });
    // jsdom lays nothing out: give each row 50px in its current order.
    const spy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      const index = [...document.querySelectorAll("[data-column-key]")].indexOf(this);
      return { top: index * 50, height: 50 } as DOMRect;
    });
    fireEvent.pointerDown(screen.getByRole("button", { name: "Reorder Moneda" }), { button: 0 });
    fireEvent(window, new MouseEvent("pointermove", { clientY: 10 }));
    expect(order()).toEqual(["Moneda", "Código", "Stock"]);
    fireEvent(window, new MouseEvent("pointerup"));
    expect(screen.getByText("Moneda dropped at position 1 of 3.")).toBeInTheDocument();
    spy.mockRestore();
  });

  it("shows one table row per column, with its samples and confidence under the name", () => {
    renderPanel({ format: confirmed() });
    const table = screen.getByRole("table", { name: "Products file columns" });
    expect(within(table).getAllByRole("columnheader").map((header) => header.textContent)).toEqual(["#", "Name", "Type", "Pricor field", "Actions"]);
    expect(rows()).toHaveLength(3);
    const nameCell = within(rows()[0]).getAllByRole("cell")[1];
    expect(within(nameCell).getByRole("textbox")).toHaveValue("Código");
    expect(within(nameCell).getByText("A1, B2")).toBeInTheDocument();
  });

  it("focuses the name of the column it adds", async () => {
    renderPanel({ format: confirmed() });
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    expect(screen.getByRole("textbox", { name: "Name of column 4" })).toHaveFocus();
  });

  it("keeps save disabled until something in the bar's state changes", async () => {
    renderPanel({ format: confirmed() });
    const save = screen.getByRole("button", { name: "Use these columns" });
    expect(screen.getByRole("status")).toHaveTextContent("In use");
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 1" }), "2");
    expect(screen.getByRole("status")).toHaveTextContent("Not in use yet");
    expect(save).toBeEnabled();
  });

  it("explains the standard format and uploads a template file", async () => {
    const props = renderPanel();
    expect(screen.getByText(/Pricor's standard columns/)).toBeInTheDocument();
    const file = new File(["Código,Stock\n"], "mi-sistema.csv");
    await userEvent.upload(screen.getByLabelText("Template file"), file);
    expect(props.onUpload).toHaveBeenCalledWith(file);
    expect(screen.queryByRole("button", { name: "Read the template" })).toBeNull();
  });

  it("adds columns by hand and saves exactly those, in that order", async () => {
    const props = renderPanel();
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 1" }), "SKU");
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 2" }), "Rubro");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Source for Rubro" }), "constant");
    await userEvent.type(screen.getByRole("textbox", { name: "Fixed value for Rubro" }), "Ferretería");
    expect(screen.getByText("Only these columns will be in the products file, in this order.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    expect(props.onSave).toHaveBeenCalledWith({ columns: [
      { name: "SKU", source: "field:supplier_code", template_index: null, kind: "code" },
      { name: "Rubro", source: "constant:Ferretería", template_index: null, kind: "text" },
    ], pricing: null, fileStyle: null });
  });

  it("shows each template column with its samples and proposal, applied only on save", async () => {
    const props = renderPanel({ format: format() });
    expect(rows()).toHaveLength(3);
    expect(within(rows()[0]).getByRole("textbox", { name: "Name of column 1" })).toHaveValue("Código");
    expect(within(rows()[0]).getByText("A1, B2")).toBeInTheDocument();
    expect(within(rows()[0]).getByText("Automatic suggestion · high confidence")).toBeInTheDocument();
    expect(within(rows()[1]).getByText("Automatic detection")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Source for Código" })).toHaveValue("field:supplier_code");
    expect(screen.getByRole("combobox", { name: "Source for Stock" })).toHaveValue("empty");
    expect(screen.getByRole("textbox", { name: "Fixed value for Moneda" })).toHaveValue("ARS");
    expect(screen.getByText("Not in use yet: save to use these columns.")).toBeInTheDocument();
    expect(props.onSave).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    expect(props.onSave).toHaveBeenCalledWith({ columns: [
      { name: "Código", source: "field:supplier_code", template_index: 0, kind: "code" },
      { name: "Stock", source: "empty", template_index: 1, kind: "text" },
      { name: "Moneda", source: "constant:ARS", template_index: 2, kind: "text" },
    ], pricing: null, fileStyle: null });
  });

  it("renames, reorders, removes and adds columns on top of a template", async () => {
    const props = renderPanel({ format: confirmed() });
    expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled(); // nothing changed yet
    const name = screen.getByRole("textbox", { name: "Name of column 2" });
    await userEvent.clear(name);
    await userEvent.type(name, "Existencia");
    await userEvent.click(screen.getByRole("button", { name: "Move Existencia up" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove Moneda" }));
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 3" }), "Costo");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Source for Costo" }), "field:unit_cost_net");
    expect(screen.getByText("Not in use yet: save to use these columns.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    expect(props.onSave).toHaveBeenCalledWith({ columns: [
      { name: "Existencia", source: "empty", template_index: 1, kind: "text" },
      { name: "Código", source: "field:supplier_code", template_index: 0, kind: "code" },
      { name: "Costo", source: "field:unit_cost_net", template_index: null, kind: "price" },
    ], pricing: null, fileStyle: null });
  });

  it("says what is missing and blocks saving until every column is valid", async () => {
    renderPanel();
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
    expect(screen.getAllByText("Give this column a name.")).toHaveLength(2);
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 1" }), "SKU");
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 2" }), "sku ");
    expect(screen.getByText("Another column already has this name.")).toBeInTheDocument();
    await userEvent.clear(screen.getByRole("textbox", { name: "Name of column 2" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Name of column 2" }), "Nota");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Source for Nota" }), "constant");
    expect(screen.getByText("Type the fixed value.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
  });

  it("names Pricor fields in plain words", async () => {
    renderPanel();
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    const source = screen.getByRole("combobox", { name: "Source for column 1" });
    const labels = within(source).getAllByRole("option").map((option) => option.textContent);
    expect(labels).toEqual(["Product code", "Description", "Net unit cost", "Currency", "Row in the supplier file", "Selling price (set the markup first)", "Leave empty", "Fixed value"]);
  });

  it("says when the columns are in use and can go back to the standard ones", async () => {
    const props = renderPanel({ format: confirmed() });
    expect(screen.getByText("In use: the products file has exactly these columns, in this order.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Use standard columns" }));
    expect(props.onRemove).toHaveBeenCalled();
  });

  it("discards unsaved hand-made columns without calling the server", async () => {
    const props = renderPanel();
    await userEvent.click(screen.getByRole("button", { name: "Add column" }));
    await userEvent.click(screen.getByRole("button", { name: "Use standard columns" }));
    expect(screen.queryAllByRole("row")).toHaveLength(0);
    expect(props.onRemove).not.toHaveBeenCalled();
  });

  it("shows the animated loader while the format loads", () => {
    renderPanel({ loading: true });
    expect(screen.getByRole("status")).toHaveClass("tape-loader");
  });

  it("accepts PDF templates and says which file types it reads", () => {
    renderPanel({ format: confirmed() });
    expect(screen.getByLabelText("Template file")).toHaveAttribute("accept", expect.stringContaining(".pdf"));
    expect(screen.getByText(/Excel \(\.xlsx, \.xls\), CSV or PDF/)).toBeInTheDocument();
  });

  it("reads a dropped file at once", () => {
    const props = renderPanel();
    const file = new File(["x"], "plantilla.pdf");
    fireEvent.drop(screen.getByText("Drag the template here").closest(".dropzone")!, { dataTransfer: { files: [file] } });
    expect(props.onUpload).toHaveBeenCalledWith(file);
  });

  describe("column types", () => {
    const type = (name: string) => screen.getByRole("combobox", { name: `Type of ${name}` });
    const source = (name: string) => screen.getByRole("combobox", { name: `Source for ${name}` });

    it("offers the five types in store words", () => {
      renderPanel({ format: confirmed() });
      expect(within(type("Código")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Text", "Description", "Code", "Number", "Price"]);
    });

    it("starts from the saved type, or the one the source implies", () => {
      renderPanel({ format: { ...confirmed(), columns: confirmed().columns.map((c, i) => (i === 1 ? { ...c, kind: "number" as const } : c)) } });
      expect(type("Código")).toHaveValue("code");
      expect(type("Stock")).toHaveValue("number");
      expect(type("Moneda")).toHaveValue("text");
    });

    it("suggests the source when the type changes from an empty source or another type's field", async () => {
      renderPanel({ format: confirmed() });
      await userEvent.selectOptions(type("Stock"), "price");
      expect(source("Stock")).toHaveValue("field:unit_cost_net");
      await userEvent.selectOptions(type("Código"), "description");
      expect(source("Código")).toHaveValue("field:description");
    });

    it("keeps the source when it already fits the type or is a fixed value", async () => {
      renderPanel({ format: confirmed() });
      await userEvent.selectOptions(type("Código"), "code");
      expect(source("Código")).toHaveValue("field:supplier_code");
      await userEvent.selectOptions(type("Moneda"), "price");
      expect(source("Moneda")).toHaveValue("constant");
      await userEvent.selectOptions(type("Stock"), "text");
      expect(source("Stock")).toHaveValue("empty");
    });

    it("sets the type from the chosen field", async () => {
      renderPanel({ format: confirmed() });
      await userEvent.selectOptions(source("Stock"), "field:unit_cost_net");
      expect(type("Stock")).toHaveValue("price");
      await userEvent.selectOptions(source("Stock"), "field:currency");
      expect(type("Stock")).toHaveValue("text");
    });

    it("sends the chosen type in the saved definitions", async () => {
      const props = renderPanel({ format: confirmed() });
      await userEvent.selectOptions(type("Stock"), "price");
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({ columns: [
        { name: "Código", source: "field:supplier_code", template_index: 0, kind: "code" },
        { name: "Stock", source: "field:unit_cost_net", template_index: 1, kind: "price" },
        { name: "Moneda", source: "constant:ARS", template_index: 2, kind: "text" },
      ], pricing: null, fileStyle: null });
    });
  });

  describe("template mismatch", () => {
    it("hides the rows behind an alert that says what was not recognised", () => {
      renderPanel({ format: mismatching() });
      expect(screen.getByRole("alert")).toHaveTextContent("This file does not look like a product list: we recognised 1 of 3 columns. We did not recognise: Stock, Moneda. Is this the right file?");
      expect(screen.queryAllByRole("row")).toHaveLength(0);
      expect(screen.queryByRole("button", { name: "Use these columns" })).toBeNull();
    });

    it("shows the rows after the user confirms the file", async () => {
      renderPanel({ format: mismatching() });
      await userEvent.click(screen.getByRole("button", { name: "Yes, use this file" }));
      expect(rows()).toHaveLength(3);
      expect(screen.queryByRole("button", { name: "Yes, use this file" })).toBeNull();
    });

    it("removes the format and clears the chosen file when the user picked the wrong one", async () => {
      const props = renderPanel({ format: mismatching() });
      await userEvent.upload(screen.getByLabelText("Template file"), new File(["x"], "otro.csv"));
      await userEvent.click(screen.getByRole("button", { name: "I picked the wrong file" }));
      expect(props.onRemove).toHaveBeenCalled();
      expect(screen.getByLabelText("Template file")).toHaveValue("");
      expect(screen.getByText("Drag the template here")).toBeInTheDocument();
    });

    it("does not warn when the fit is good or unknown", () => {
      renderPanel({ format: format({ fit: { matched: 3, total: 3, unmatched: [], mismatch: false } }) });
      expect(rows()).toHaveLength(3);
      expect(screen.queryByRole("alert")).toBeNull();
    });
  });
  describe("selling price", () => {
    it("shows pricing locked, with the reason, before a format is saved", async () => {
      const props = renderPanel();
      const group = screen.getByRole("group", { name: "Selling price" });
      expect(group).toBeDisabled();
      expect(group).toHaveAccessibleDescription("Save the columns to set up the selling price.");
      expect(screen.getByLabelText("Markup on cost (%)")).toBeDisabled();
      expect(screen.queryByRole("button", { name: "Save markup" })).toBeNull();
      await userEvent.click(screen.getByRole("button", { name: "Add column" }));
      const option = sellingPrice("Source for column 1");
      expect(option).toHaveTextContent("Selling price (set the markup first)");
      expect(option).toBeDisabled();
      await userEvent.type(screen.getByRole("textbox", { name: "Name of column 1" }), "SKU");
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({ columns: [expect.objectContaining({ name: "SKU" })], pricing: null, fileStyle: null });
      expect(props.onSavePricing).not.toHaveBeenCalled();
    });

    it("keeps the source disabled with its reason while no markup is set", () => {
      renderPanel({ format: withPricing(null) });
      const option = sellingPrice("Source for Código");
      expect(option).toHaveTextContent("Selling price (set the markup first)");
      expect(option).toBeDisabled();
      expect(sellingPriceCurrency("Source for Código")).toBeNull();
      expect(screen.getByLabelText("Round up")).toBeDisabled();
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
      expect(screen.queryByRole("button", { name: "Remove markup" })).toBeNull();
    });

    it("offers the source once a markup is stored, never preselected", () => {
      renderPanel({ format: withPricing("30") });
      const option = sellingPrice("Source for Código");
      expect(option).toHaveTextContent("Selling price");
      expect(option).not.toBeDisabled();
      expect(sellingPriceCurrency("Source for Código")).not.toBeDisabled();
      expect(screen.getByRole("combobox", { name: "Source for Código" })).toHaveValue("field:supplier_code");
    });

    it("saves a markup-only change exactly as typed, with no columns", async () => {
      const props = renderPanel({ format: withPricing(null) });
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
      await userEvent.type(screen.getByLabelText("Markup on cost (%)"), "30.5");
      await userEvent.selectOptions(screen.getByLabelText("Round up"), "10");
      expect(screen.getByText("The selling price has unsaved changes: save to use them.")).toBeInTheDocument();
      expect(screen.queryByText(/^In use:/)).toBeNull();
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({ columns: null, pricing: { markup_percent: "30.5", round_up_to: 10, vat_percent: null }, fileStyle: null });
      expect(props.onSavePricing).not.toHaveBeenCalled();
    });

    it("sends the changed columns and the changed markup together", async () => {
      const props = renderPanel({ format: withPricing("30") });
      await userEvent.type(screen.getByLabelText("Markup on cost (%)"), "5");
      const name = screen.getByRole("textbox", { name: "Name of column 1" });
      await userEvent.clear(name);
      await userEvent.type(name, "SKU");
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({
        columns: expect.arrayContaining([expect.objectContaining({ name: "SKU" })]),
        pricing: { markup_percent: "305", round_up_to: null, vat_percent: null }, fileStyle: null,
      });
    });

    it("keeps the save key off while an invalid markup sits next to changed columns", async () => {
      renderPanel({ format: withPricing("30") });
      const name = screen.getByRole("textbox", { name: "Name of column 1" });
      await userEvent.clear(name);
      await userEvent.type(name, "SKU");
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeEnabled();
      await userEvent.type(screen.getByLabelText("Markup on cost (%)"), "x");
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
    });

    it("sends an empty field as a clear, and the clear key clears at once", async () => {
      const props = renderPanel({ format: withPricing("30", 50) });
      expect(screen.getByLabelText("Markup on cost (%)")).toHaveValue("30");
      expect(screen.getByLabelText("Round up")).toHaveValue("50");
      await userEvent.clear(screen.getByLabelText("Markup on cost (%)"));
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenLastCalledWith({ columns: null, pricing: { markup_percent: null, round_up_to: null, vat_percent: null }, fileStyle: null });
      await userEvent.click(screen.getByRole("button", { name: "Remove markup" }));
      expect(props.onSavePricing).toHaveBeenLastCalledWith({ markup_percent: null, round_up_to: null, vat_percent: null });
    });

    it("updates the example as the markup and the round-up change", async () => {
      renderPanel({ format: withPricing(null) });
      expect(screen.getByText("Type a percentage to see an example.")).toBeInTheDocument();
      await userEvent.type(screen.getByLabelText("Markup on cost (%)"), "30,5");
      expect(screen.getByText("Cost $100.00 → $130.50")).toBeInTheDocument();
      await userEvent.selectOptions(screen.getByLabelText("Round up"), "10");
      expect(screen.getByText("Cost $100.00 → $140.00")).toBeInTheDocument();
      await userEvent.selectOptions(screen.getByLabelText("Round up"), "100");
      expect(screen.getByText("Cost $100.00 → $200.00")).toBeInTheDocument();
    });

    it("adds VAT only when asked, starting at 21 %, and sends the rate as typed", async () => {
      const props = renderPanel({ format: withPricing("30") });
      const option = screen.getByRole("checkbox", { name: "Add VAT to the selling price" });
      expect(option).not.toBeChecked();
      expect(option).toHaveAccessibleDescription(/only if your costs do not include VAT/);
      expect(screen.queryByLabelText("VAT when the list does not say (%)")).toBeNull();
      expect(screen.getByText("Cost $100.00 → $130.00")).toBeInTheDocument();
      await userEvent.click(option);
      const rate = screen.getByLabelText("VAT when the list does not say (%)");
      expect(rate).toHaveValue("21");
      expect(screen.getByText("Cost $100.00 → $157.30, VAT included")).toBeInTheDocument();
      await userEvent.selectOptions(screen.getByLabelText("Round up"), "10");
      expect(screen.getByText("Cost $100.00 → $160.00, VAT included")).toBeInTheDocument();
      await userEvent.clear(rate);
      await userEvent.type(rate, "10,5");
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({ columns: null, pricing: { markup_percent: "30", round_up_to: 10, vat_percent: "10,5" }, fileStyle: null });
    });

    it("shows a stored VAT rate and turns it off", async () => {
      const props = renderPanel({ format: withPricing("30", null, undefined, "10.5") });
      expect(screen.getByLabelText("VAT when the list does not say (%)")).toHaveValue("10.5");
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
      await userEvent.click(screen.getByRole("checkbox", { name: "Add VAT to the selling price" }));
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({ columns: null, pricing: { markup_percent: "30", round_up_to: null, vat_percent: null }, fileStyle: null });
    });

    it("refuses an empty or out-of-range VAT rate, and needs a markup first", async () => {
      renderPanel({ format: withPricing(null) });
      const option = screen.getByRole("checkbox", { name: "Add VAT to the selling price" });
      expect(option).toBeDisabled();
      await userEvent.type(screen.getByLabelText("Markup on cost (%)"), "30");
      await userEvent.click(option);
      const rate = screen.getByLabelText("VAT when the list does not say (%)");
      for (const bad of ["", "0", "101", "x"]) {
        await userEvent.clear(rate);
        if (bad) await userEvent.type(rate, bad);
        expect(rate).toBeInvalid();
        expect(rate).toHaveAccessibleDescription("Type a percentage above 0 and up to 100.");
        expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
      }
    });

    it("writes the example with Spanish number marks", async () => {
      renderWithI18n(<OutputFormatPanel format={withPricing(null)} loading={false} busy={false} error={null} fields={fields} onUpload={vi.fn()} onSave={vi.fn()} onRemove={vi.fn()} onSavePricing={vi.fn()} />, "es");
      await userEvent.type(screen.getByLabelText("Ganancia sobre costo (%)"), "30");
      expect(screen.getByText("Costo $100,00 → $130,00")).toBeInTheDocument();
      expect(screen.getByLabelText("Redondear hacia arriba")).toBeInTheDocument();
      expect(screen.getByRole("option", { name: "Sin redondeo" })).toBeInTheDocument();
    });

    it("treats a stored decimal markup shown with a Spanish comma as unchanged", async () => {
      const onSave = vi.fn();
      renderWithI18n(<OutputFormatPanel format={withPricing("30.5", 10)} loading={false} busy={false} error={null} fields={fields} onUpload={vi.fn()} onSave={onSave} onRemove={vi.fn()} onSavePricing={vi.fn()} />, "es");
      expect(screen.getByLabelText("Ganancia sobre costo (%)")).toHaveValue("30,5");
      expect(screen.getByRole("button", { name: "Usar estas columnas" })).toBeDisabled();
      // The same value typed with a dot is still no change.
      await userEvent.clear(screen.getByLabelText("Ganancia sobre costo (%)"));
      await userEvent.type(screen.getByLabelText("Ganancia sobre costo (%)"), "30.5");
      expect(screen.getByRole("button", { name: "Usar estas columnas" })).toBeDisabled();
      await userEvent.clear(screen.getByLabelText("Ganancia sobre costo (%)"));
      await userEvent.type(screen.getByLabelText("Ganancia sobre costo (%)"), "31");
      expect(screen.getByRole("button", { name: "Usar estas columnas" })).toBeEnabled();
    });

    it("refuses a markup outside 0 to 1000 before asking the server", async () => {
      const props = renderPanel({ format: withPricing(null) });
      for (const bad of ["0", "1001", "abc", "-5"]) {
        const input = screen.getByLabelText("Markup on cost (%)");
        await userEvent.clear(input);
        await userEvent.type(input, bad);
        expect(screen.getByText("Type a percentage above 0 and up to 1000.")).toBeInTheDocument();
        expect(input).toBeInvalid();
        expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
      }
      expect(props.onSave).not.toHaveBeenCalled();
    });

    it("shows the server error", () => {
      renderPanel({ format: withPricing(null), error: "The server rejected that." });
      expect(screen.getByRole("alert")).toHaveTextContent("The server rejected that.");
    });

    it("keeps column edits in progress when the server answers a pricing save", async () => {
      const base = confirmed();
      const props: React.ComponentProps<typeof OutputFormatPanel> = {
        format: withPricing(null, null, base), loading: false, busy: false, error: null, fields,
        onUpload: vi.fn(), onSave: vi.fn(), onRemove: vi.fn(), onSavePricing: vi.fn(),
      };
      const { rerender } = renderWithI18n(<OutputFormatPanel {...props} />);
      const name = screen.getByRole("textbox", { name: "Name of column 1" });
      await userEvent.clear(name);
      await userEvent.type(name, "SKU");
      rerender(<OutputFormatPanel {...props} format={withPricing("30", null, base)} />);
      expect(screen.getByRole("textbox", { name: "Name of column 1" })).toHaveValue("SKU");
      expect(screen.getByLabelText("Markup on cost (%)")).toHaveValue("30");
      expect(sellingPrice("Source for SKU")).not.toBeDisabled();
    });

    it("keeps the option for a column that already uses it, even without a markup", () => {
      const base = confirmed();
      const used = { ...base, columns: base.columns.map((column, i) => (i === 0 ? { ...column, source: "field:selling_price" as const } : column)) };
      renderPanel({ format: withPricing(null, null, used) });
      expect(screen.getByRole("combobox", { name: "Source for Código" })).toHaveValue("field:selling_price");
    });
  });

  describe("file style", () => {
    const withStyle = (hasStyle: boolean, style: "standard" | "template" = "standard"): OutputFormat => ({
      ...confirmed(),
      file_style: style,
      template_has_style: hasStyle,
    });
    const templateOption = () => screen.getByRole("radio", { name: "My template's" });

    it("is hidden while no format is saved", () => {
      renderPanel();
      expect(screen.queryByRole("radio", { name: "Pricor standard" })).toBeNull();
    });

    it("disables the template option with a reason when the template has no style", () => {
      renderPanel({ format: withStyle(false) });
      expect(screen.getByRole("radio", { name: "Pricor standard" })).toBeChecked();
      expect(templateOption()).toBeDisabled();
      expect(templateOption()).toHaveAccessibleDescription("Available when you upload an .xlsx template with formatting.");
    });

    it("enables the template option when the template has a style", () => {
      renderPanel({ format: withStyle(true) });
      expect(templateOption()).toBeEnabled();
    });

    it("saves a style change alone with the single save key", async () => {
      const props = renderPanel({ format: withStyle(true) });
      const save = screen.getByRole("button", { name: "Use these columns" });
      expect(save).toBeDisabled();
      await userEvent.click(templateOption());
      expect(screen.getByText("The file style has unsaved changes: save to use it.")).toBeInTheDocument();
      expect(save).toBeEnabled();
      await userEvent.click(save);
      expect(props.onSave).toHaveBeenCalledWith({ columns: null, pricing: null, fileStyle: "template" });
    });

    it("sends the style together with changed columns", async () => {
      const props = renderPanel({ format: withStyle(true) });
      await userEvent.type(screen.getByRole("textbox", { name: "Name of column 1" }), "X");
      await userEvent.click(templateOption());
      await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
      expect(props.onSave).toHaveBeenCalledWith({ columns: expect.any(Array), pricing: null, fileStyle: "template" });
    });

    it("returns to the stored style when the server answers with another one", async () => {
      const props = renderPanel({ format: withStyle(true) });
      await userEvent.click(templateOption());
      expect(templateOption()).toBeChecked();
      await userEvent.click(screen.getByRole("radio", { name: "Pricor standard" }));
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
      expect(props.onSave).not.toHaveBeenCalled();
    });
  });
});
