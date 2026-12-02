import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type OutputFormatApiClient } from "../api/client";
import type { OutputFormat } from "../api/types";
import { renderWithI18n } from "../test/render";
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
    expect(await screen.findByRole("alert")).toHaveTextContent("Ocurrió un error inesperado (detalle: The server answered 502.).");
  });

  it("translates a loading error again when the interface language changes", async () => {
    const api = fakeApi({
      getOutputFormat: vi.fn().mockRejectedValue(new ApiError(502, "unexpected_response", "The server answered 502.")),
    });
    const view = renderWithI18n(<OutputFormatContainer api={api} />, "en");
    expect(await screen.findByRole("alert")).not.toHaveTextContent("Ocurrió");

    view.rerender(<OutputFormatContainer api={api} />, "es");

    expect(await screen.findByRole("alert")).toHaveTextContent("Ocurrió un error inesperado (detalle: The server answered 502.).");
  });

  it("offers every product field before any format is stored", async () => {
    renderWithI18n(<OutputFormatContainer api={fakeApi()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add column" }));
    const options = screen.getByRole("combobox", { name: "Source for column 1" }).querySelectorAll("option");
    expect(options).toHaveLength(18); // 15 fields, the locked selling price, empty and fixed value
    expect([...options].map((o) => o.textContent)).toContain("Category");
  });

  it("saves the markup through the pricing endpoint and shows the server's refusal", async () => {
    const withMarkup: OutputFormat = { ...confirmed, pricing: { markup_percent: "30", round_up_to: 10 }, selling_price_source: "field:selling_price" };
    const api = fakeApi({
      getOutputFormat: vi.fn().mockResolvedValue({ ...confirmed, pricing: { markup_percent: null, round_up_to: null }, selling_price_source: "field:selling_price" }),
      setOutputPricing: vi.fn().mockResolvedValueOnce(withMarkup).mockRejectedValueOnce(new ApiError(422, "invalid_input", "bad")),
    });
    renderWithI18n(<OutputFormatContainer api={api} />);
    await userEvent.type(await screen.findByLabelText("Markup on cost (%)"), "30");
    await userEvent.selectOptions(screen.getByLabelText("Round up"), "10");
    await userEvent.click(screen.getByRole("button", { name: "Save markup" }));
    expect(api.setOutputPricing).toHaveBeenCalledWith({ markup_percent: "30", round_up_to: 10 });
    await userEvent.click(await screen.findByRole("button", { name: "Remove markup" }));
    expect(api.setOutputPricing).toHaveBeenLastCalledWith({ markup_percent: null, round_up_to: null });
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
