import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type OutputFormatApiClient } from "../../shared/api/client";
import type { OutputFormat } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { OutputFormatContainer } from "./OutputFormatContainer";

const proposed: OutputFormat = {
  name: "mi-sistema.csv",
  state: "proposed",
  fields: ["supplier_code", "unit_cost_net"],
  columns: [
    { index: 0, name: "Código", samples: [], proposal: { source: "field:supplier_code", proposed_by: "heuristics", confidence: 0.6 }, source: null },
    { index: 1, name: "Costo", samples: [], proposal: { source: "field:unit_cost_net", proposed_by: "heuristics", confidence: 0.6 }, source: null },
  ],
};
const confirmed: OutputFormat = { ...proposed, state: "confirmed", columns: proposed.columns.map((column) => ({ ...column, source: column.proposal.source })) };

function fakeApi(overrides: Partial<OutputFormatApiClient> = {}): OutputFormatApiClient {
  return {
    getOutputFormat: vi.fn().mockResolvedValue(null),
    uploadOutputFormat: vi.fn().mockResolvedValue(proposed),
    confirmOutputFormat: vi.fn().mockResolvedValue(confirmed),
    defineOutputFormat: vi.fn().mockResolvedValue(confirmed),
    deleteOutputFormat: vi.fn().mockResolvedValue(undefined),
    setOutputPricing: vi.fn().mockResolvedValue(confirmed),
    setOutputStyle: vi.fn().mockResolvedValue(confirmed),
    ...overrides,
  };
}

describe("OutputFormatContainer", () => {
  it("loads the stored format once and reports it", async () => {
    const onChange = vi.fn();
    const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(confirmed) });
    renderWithI18n(<OutputFormatContainer api={api} onChange={onChange} />);
    expect(await screen.findByText("In use: the products file has exactly these columns, in this order.")).toBeInTheDocument();
    expect(onChange).toHaveBeenCalledWith(confirmed);
    expect(api.getOutputFormat).toHaveBeenCalledTimes(1);
  });

  it("uploads a template, saves the proposal and can go back to the standard columns", async () => {
    const onChange = vi.fn();
    const api = fakeApi();
    renderWithI18n(<OutputFormatContainer api={api} onChange={onChange} />);
    const file = new File(["Código,Costo\n"], "mi-sistema.csv");
    await userEvent.upload(await screen.findByLabelText("Template file"), file);
    expect(api.uploadOutputFormat).toHaveBeenCalledWith(file);
    expect(await screen.findByText("Not in use yet: save to use these columns.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    expect(api.defineOutputFormat).toHaveBeenCalledWith([
      { name: "Código", source: "field:supplier_code", template_index: 0, kind: "code" },
      { name: "Costo", source: "field:unit_cost_net", template_index: 1, kind: "price" },
    ]);
    expect(await screen.findByText("In use: the products file has exactly these columns, in this order.")).toBeInTheDocument();
    expect(onChange).toHaveBeenLastCalledWith(confirmed);

    await userEvent.click(screen.getByRole("button", { name: "Use standard columns" }));
    expect(api.deleteOutputFormat).toHaveBeenCalled();
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith(null));
    expect(screen.getByText(/Pricor's standard columns/)).toBeInTheDocument();
  });

  it("says when the standard columns were changed and undoes the changes", async () => {
    const standardColumnsApi = {
      getStandardColumns: vi.fn().mockResolvedValue({ customized: true, hidden: ["currency"], names: {} }),
      chooseStandardColumns: vi.fn(),
      resetStandardColumns: vi.fn().mockResolvedValue(undefined),
    };
    renderWithI18n(<OutputFormatContainer api={fakeApi()} standardColumnsApi={standardColumnsApi} />);
    expect(await screen.findByText(/with the changes you made while reviewing a list/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Go back to the standard columns" }));
    expect(standardColumnsApi.resetStandardColumns).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/You can hide, rename and reorder them while reviewing a list/)).toBeInTheDocument();
  });

  it("shows the server's message when a template cannot be read", async () => {
    const api = fakeApi({ uploadOutputFormat: vi.fn().mockRejectedValue(new ApiError(422, "invalid_template", "The template has no column names.")) });
    renderWithI18n(<OutputFormatContainer api={api} />);
    await userEvent.upload(await screen.findByLabelText("Template file"), new File([""], "vacio.csv"));
    expect(await screen.findByRole("alert")).toHaveTextContent("The template has no column names.");
  });

  it("localizes ApiError message in Spanish instead of showing raw error", async () => {
    const api = fakeApi({
      uploadOutputFormat: vi.fn().mockRejectedValue(new ApiError(502, "unexpected_response", "The server answered 502.")),
    });
    renderWithI18n(<OutputFormatContainer api={api} />, "es");
    await userEvent.upload(await screen.findByLabelText("Archivo de plantilla"), new File([""], "vacio.csv"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Ocurrió un error inesperado.");
    expect(alert).not.toHaveTextContent("The server answered 502");
  });

  it("translates a loading error again when the interface language changes", async () => {
    const api = fakeApi({
      getOutputFormat: vi.fn().mockRejectedValue(new ApiError(502, "unexpected_response", "The server answered 502.")),
    });
    const view = renderWithI18n(<OutputFormatContainer api={api} />, "en");
    expect(await screen.findByRole("alert")).not.toHaveTextContent("Ocurrió");

    view.rerender(<OutputFormatContainer api={api} />, "es");

    expect(await screen.findByRole("alert")).toHaveTextContent("Ocurrió un error inesperado.");
  });

  it("offers every product field before any format is stored", async () => {
    renderWithI18n(<OutputFormatContainer api={fakeApi()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add column" }));
    const options = screen.getByRole("combobox", { name: "Source for column 1" }).querySelectorAll("option");
    expect(options).toHaveLength(18); // 15 fields, the locked selling price, empty and fixed value
    expect([...options].map((o) => o.textContent)).toContain("Category");
  });

  describe("selling price", () => {
    const none = { markup_percent: null, round_up_to: null, vat_percent: null };
    const stored = (markup: string | null): OutputFormat => ({
      ...confirmed,
      pricing: { markup_percent: markup, round_up_to: null, vat_percent: null },
      selling_price_source: "field:selling_price",
    });
    const markup = () => screen.findByLabelText("Markup on cost (%)");
    const save = () => userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    const rename = async (to: string) => {
      const name = await screen.findByRole("textbox", { name: "Name of column 1" });
      await userEvent.clear(name);
      await userEvent.type(name, to);
    };

    it("saves a markup-only change through the pricing endpoint alone", async () => {
      const onChange = vi.fn();
      const api = fakeApi({
        getOutputFormat: vi.fn().mockResolvedValue(stored(null)),
        setOutputPricing: vi.fn().mockResolvedValue(stored("30")),
      });
      renderWithI18n(<OutputFormatContainer api={api} onChange={onChange} />);
      await userEvent.type(await markup(), "30");
      await userEvent.selectOptions(screen.getByLabelText("Round up"), "10");
      await save();
      expect(api.setOutputPricing).toHaveBeenCalledWith({ markup_percent: "30", round_up_to: 10, vat_percent: null });
      expect(api.defineOutputFormat).not.toHaveBeenCalled();
      await waitFor(() => expect(onChange).toHaveBeenLastCalledWith(stored("30")));
      expect(await screen.findByRole("button", { name: "Remove markup" })).toBeInTheDocument();
    });

    it("saves a new markup before the changed columns", async () => {
      const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(stored(null)), setOutputPricing: vi.fn().mockResolvedValue(stored("30")) });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.type(await markup(), "30");
      await save();
      await waitFor(() => expect(api.defineOutputFormat).toHaveBeenCalledTimes(1));
      expect(api.setOutputPricing).toHaveBeenCalledWith({ markup_percent: "30", round_up_to: null, vat_percent: null });
      expect(vi.mocked(api.setOutputPricing).mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(api.defineOutputFormat).mock.invocationCallOrder[0]);
    });

    it("saves the changed columns before clearing the markup", async () => {
      const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(stored("30")), setOutputPricing: vi.fn().mockResolvedValue(stored(null)) });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.clear(await markup());
      await save();
      await waitFor(() => expect(api.setOutputPricing).toHaveBeenCalledWith(none));
      expect(api.defineOutputFormat).toHaveBeenCalledTimes(1);
      expect(vi.mocked(api.defineOutputFormat).mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(api.setOutputPricing).mock.invocationCallOrder[0]);
    });

    it("stops at a failed pricing save, skips the columns and shows the error", async () => {
      const api = fakeApi({
        getOutputFormat: vi.fn().mockResolvedValue(stored(null)),
        setOutputPricing: vi.fn().mockRejectedValue(new ApiError(422, "invalid_input", "The markup was refused.")),
      });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.type(await markup(), "30");
      await save();
      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(api.defineOutputFormat).not.toHaveBeenCalled();
      expect(screen.getByRole("textbox", { name: "Name of column 1" })).toHaveValue("SKU");
    });

    it("keeps the save key off for an invalid markup even when the columns changed", async () => {
      const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(stored(null)) });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.type(await markup(), "abc");
      expect(screen.getByRole("button", { name: "Use these columns" })).toBeDisabled();
    });

    it("clears the stored markup at once with the remove key", async () => {
      const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(stored("30")), setOutputPricing: vi.fn().mockResolvedValue(stored(null)) });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await userEvent.click(await screen.findByRole("button", { name: "Remove markup" }));
      expect(api.setOutputPricing).toHaveBeenCalledWith(none);
      expect(api.defineOutputFormat).not.toHaveBeenCalled();
    });

    it("saves only the columns while no format is stored, without calling pricing", async () => {
      const api = fakeApi();
      renderWithI18n(<OutputFormatContainer api={api} />);
      await userEvent.click(await screen.findByRole("button", { name: "Add column" }));
      await userEvent.type(screen.getByRole("textbox", { name: "Name of column 1" }), "SKU");
      await save();
      expect(api.defineOutputFormat).toHaveBeenCalledTimes(1);
      expect(api.setOutputPricing).not.toHaveBeenCalled();
    });
  });

  describe("file style", () => {
    const styled = (style: "standard" | "template" = "standard"): OutputFormat => ({ ...confirmed, file_style: style, template_has_style: true });
    const save = () => userEvent.click(screen.getByRole("button", { name: "Use these columns" }));
    const rename = async (to: string) => {
      const name = await screen.findByRole("textbox", { name: "Name of column 1" });
      await userEvent.clear(name);
      await userEvent.type(name, to);
    };

    it("saves a style-only change through the style endpoint alone", async () => {
      const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(styled()), setOutputStyle: vi.fn().mockResolvedValue(styled("template")) });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await userEvent.click(await screen.findByRole("radio", { name: "My template's" }));
      await save();
      await waitFor(() => expect(api.setOutputStyle).toHaveBeenCalledWith("template"));
      expect(api.defineOutputFormat).not.toHaveBeenCalled();
      expect(api.setOutputPricing).not.toHaveBeenCalled();
      expect(await screen.findByRole("radio", { name: "My template's" })).toBeChecked();
    });

    it("saves the columns before the style", async () => {
      const api = fakeApi({ getOutputFormat: vi.fn().mockResolvedValue(styled()), setOutputStyle: vi.fn().mockResolvedValue(styled("template")) });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.click(screen.getByRole("radio", { name: "My template's" }));
      await save();
      await waitFor(() => expect(api.setOutputStyle).toHaveBeenCalledWith("template"));
      expect(vi.mocked(api.defineOutputFormat).mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(api.setOutputStyle).mock.invocationCallOrder[0]);
    });

    it("saves pricing, then the columns, then the style", async () => {
      const withMarkup = { ...styled(), pricing: { markup_percent: "30", round_up_to: null, vat_percent: null }, selling_price_source: "field:selling_price" } as OutputFormat;
      const api = fakeApi({
        getOutputFormat: vi.fn().mockResolvedValue({ ...styled(), pricing: { markup_percent: null, round_up_to: null, vat_percent: null }, selling_price_source: "field:selling_price" }),
        setOutputPricing: vi.fn().mockResolvedValue(withMarkup),
        defineOutputFormat: vi.fn().mockResolvedValue(withMarkup),
        setOutputStyle: vi.fn().mockResolvedValue({ ...withMarkup, file_style: "template" }),
      });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.type(await screen.findByLabelText("Markup on cost (%)"), "30");
      await userEvent.click(screen.getByRole("radio", { name: "My template's" }));
      await save();
      await waitFor(() => expect(api.setOutputStyle).toHaveBeenCalledTimes(1));
      const order = [api.setOutputPricing, api.defineOutputFormat, api.setOutputStyle].map((fn) => vi.mocked(fn).mock.invocationCallOrder[0]);
      expect(order).toEqual([...order].sort((a, b) => a - b));
    });

    it("stops at a failed columns save, skips the style and shows the error", async () => {
      const api = fakeApi({
        getOutputFormat: vi.fn().mockResolvedValue(styled()),
        defineOutputFormat: vi.fn().mockRejectedValue(new ApiError(422, "invalid_input", "The columns were refused.")),
      });
      renderWithI18n(<OutputFormatContainer api={api} />);
      await rename("SKU");
      await userEvent.click(screen.getByRole("radio", { name: "My template's" }));
      await save();
      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(api.setOutputStyle).not.toHaveBeenCalled();
    });
  });
});
