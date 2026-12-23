import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import type { StoreItem, StoreMatchedPair, StoreReview } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { StoreUpdateContainer } from "./StoreUpdateContainer";

const item = (overrides: Partial<StoreItem> = {}): StoreItem => ({
  row_number: 2, url_id: "p", name: "Remera lisa", variant: [], sku: "R1", barcode: "",
  price: "1000.00", promotional_price: null, cost: null, ...overrides,
});

const row = (code: string, description = `Producto ${code}`) => ({
  row_number: 3, supplier_code: code, description, barcode: null, unit_cost_net: "800.00", currency: "ARS",
});

const pair = (code: string, overrides: Partial<StoreMatchedPair> = {}): StoreMatchedPair => ({
  row: row(code), item: item({ sku: code }), matched_by: ["sku"], barcode_differs: false, status: "up",
  new_price: "1200.00", cost: "800.00", change_pct: "20.00", large_change: false, promotion: null, no_price_reason: null,
  ...overrides,
});

function review(overrides: Partial<StoreReview> = {}): StoreReview {
  const matched = overrides.matched ?? [pair("R1")];
  const count = (status: string) => matched.filter((entry) => entry.status === status).length;
  return {
    import_id: "s1", supplier_name: "Norte",
    pricing: { markup_percent: "50", markup_from: "supplier", round_up_to: 100, vat_percent: "21", frozen: true },
    matched, unmatched_rows: [], unmatched_items: [],
    summary: {
      matched: matched.length, unmatched_rows: overrides.unmatched_rows?.length ?? 0, unmatched_items: overrides.unmatched_items?.length ?? 0,
      up: count("up"), down: count("down"), same: count("same"), new: count("new"), no_price: count("no_price"),
      large_changes: 0, promotions: 0, promotions_below_cost: 0,
    },
    ...overrides,
  };
}

const NO_MARKUP = { markup_percent: null, markup_from: null, round_up_to: null, vat_percent: null, frozen: false } as const;
const file = new File(["x"], "productos.csv", { type: "text/csv" });

function setup(answer: StoreReview | Error = review(), language: "en" | "es" = "en") {
  const api = { matchStore: vi.fn(() => (answer instanceof Error ? Promise.reject(answer) : Promise.resolve(answer))) };
  const markupApi = {
    getSupplierMarkup: vi.fn().mockResolvedValue({ supplier: "Norte", markup_percent: null, store_markup_percent: null }),
    setSupplierMarkup: vi.fn().mockResolvedValue({ supplier: "Norte", markup_percent: "50", store_markup_percent: null }),
  };
  const onOpenFormat = vi.fn();
  function Host() {
    const [chosen, setChosen] = useState<File | null>(null);
    return (
      <StoreUpdateContainer
        api={api} markupApi={markupApi} sessionId="s1" supplier="Norte" file={chosen} onFile={setChosen} onOpenFormat={onOpenFormat}
      />
    );
  }
  renderWithI18n(<Host />, language);
  return { api, markupApi, onOpenFormat };
}

const choose = (label = "Products file exported from Tiendanube") => userEvent.upload(screen.getByLabelText(label), file);
const section = (name: RegExp) => screen.findByRole("region", { name });

describe("StoreUpdateContainer", () => {
  it("asks for the store's file and compares it as soon as it is chosen", async () => {
    const { api } = setup();
    expect(api.matchStore).not.toHaveBeenCalled();
    await choose();
    expect(api.matchStore).toHaveBeenCalledWith("s1", file);
    const summary = await section(/^Prices in your store$/);
    expect(summary).toHaveTextContent("go up1");
    expect(screen.getByText("productos.csv")).toBeInTheDocument();
    expect(screen.getByText(/does not change your store/)).toBeInTheDocument();
  });

  it("shows both names, the variant and both prices of a match", async () => {
    setup(review({ matched: [pair("R1", { row: row("R1", "REM LISA M"), item: item({ variant: [{ property: "Talle", value: "M" }] }) })] }));
    await choose();
    const table = within(await section(/^Going up \(1\)$/));
    const cells = table.getAllByRole("row")[1];
    expect(cells).toHaveTextContent("Remera lisa");
    expect(cells).toHaveTextContent("Talle: M");
    expect(cells).toHaveTextContent("In the list: REM LISA M");
    expect(cells).toHaveTextContent("1,000.00");
    expect(cells).toHaveTextContent("1,200.00");
    expect(cells).toHaveTextContent("+20.00%");
  });

  it("puts first what needs a look, and says why", async () => {
    setup(review({ matched: [
      pair("A", { large_change: true }),
      pair("B", { barcode_differs: true, status: "same", change_pct: "0.00" }),
      pair("C", { promotion: "below_cost", item: item({ sku: "C", promotional_price: "700.00" }) }),
      pair("D", { promotion: "not_below_price", item: item({ sku: "D", promotional_price: "1300.00" }) }),
      pair("E", { promotion: "active", item: item({ sku: "E", promotional_price: "900.00" }) }),
    ] }));
    await choose();
    const rows = within(await section(/^To review \(4\)$/)).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(4);
    expect(rows[0]).toHaveTextContent("Changes more than 30%");
    expect(rows[1]).toHaveTextContent("The barcodes are different");
    expect(rows[2]).toHaveTextContent("Promotion at 700.00, below the cost of 800.00");
    expect(rows[3]).toHaveTextContent("Promotion at 1,300.00, not below the new price");
    // A healthy promotion is still announced, next to its price change.
    expect(within(await section(/^Going up/)).getByText("Promotion at 900.00, stays as it is")).toBeInTheDocument();
  });

  it("lists what did not match on either side with the reason", async () => {
    setup(review({
      unmatched_rows: [
        { row: row("X"), reason: "not_in_store", candidates: [] },
        { row: row("Y"), reason: "several_store_items", candidates: [item({ name: "Remera", variant: [{ property: "Talle", value: "S" }] }), item({ name: "Gorra" })] },
        { row: row("Z"), reason: "several_supplier_rows", candidates: [item({ name: "Media" })] },
      ],
      unmatched_items: [
        { item: item({ name: "Pinza", sku: "" }), reason: "no_code" },
        { item: item({ name: "Sierra", sku: "S1" }), reason: "no_supplier_row" },
      ],
    }));
    await choose();
    const rows = await section(/^Rows of the list without a match \(3\)$/);
    expect(rows).toHaveTextContent("No product in the store has this code");
    expect(rows).toHaveTextContent("Several store products have it: Remera (Talle: S), Gorra");
    expect(rows).toHaveTextContent("Another row of the list points to the same product: Media");
    const items = await section(/^Store products without a match \(2\)$/);
    expect(items).toHaveTextContent("It has no SKU or barcode");
    expect(items).toHaveTextContent("Not in this list");
  });

  it("finds a product by code or by either name", async () => {
    setup(review({ matched: [pair("R1", { row: row("R1", "Camión") }), pair("R2", { item: item({ name: "Gorra" }) })] }));
    await choose();
    await userEvent.type(await screen.findByRole("searchbox"), "camion");
    expect(await section(/^Going up \(1\)$/)).toHaveTextContent("Camión");
    await userEvent.clear(screen.getByRole("searchbox"));
    await userEvent.type(screen.getByRole("searchbox"), "zzz");
    expect(screen.getByText("Nothing in this review matches “zzz”.")).toBeInTheDocument();
  });

  it("says which markup, VAT and rounding were used", async () => {
    setup();
    await choose();
    expect(await screen.findByText("Markup of 50%, this supplier's own. VAT of 21% added when the list has no rate. Rounded up to 100.")).toBeInTheDocument();
    expect(screen.getByText(/fixed when you signed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change markup" })).not.toBeInTheDocument();
  });

  it("explains that there is no markup and compares again once one is saved", async () => {
    const { api, markupApi, onOpenFormat } = setup(review({ pricing: NO_MARKUP, matched: [pair("R1", { status: "no_price", new_price: null, change_pct: null, no_price_reason: "no_markup" })] }));
    await choose();
    expect(await screen.findByText(/There is no markup, so no new price is proposed/)).toBeInTheDocument();
    expect(await section(/^Matched, without a new price \(1\)$/)).toHaveTextContent("No markup is set");
    await userEvent.click(screen.getByRole("button", { name: "Set VAT and rounding" }));
    expect(onOpenFormat).toHaveBeenCalled();
    await userEvent.click(await screen.findByRole("button", { name: "Set a markup for this supplier" }));
    expect(screen.queryByText(/able to sign/)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Markup on cost for Norte (%)"), "50{Enter}");
    expect(markupApi.setSupplierMarkup).toHaveBeenCalledWith("Norte", "50");
    await waitFor(() => expect(api.matchStore).toHaveBeenCalledTimes(2));
  });

  it("says why a matched product has no price", async () => {
    setup(review({ matched: [
      pair("U", { status: "no_price", new_price: null, no_price_reason: "other_currency", row: { ...row("U"), currency: "USD" } }),
      pair("Z", { status: "no_price", new_price: null, no_price_reason: "no_cost" }),
    ] }));
    await choose();
    const region = await section(/^Matched, without a new price \(2\)$/);
    expect(region).toHaveTextContent("The cost is in USD and was not converted to pesos");
    expect(region).toHaveTextContent("The cost is zero");
  });

  it("drops the previous review when another file fails, and names the problem in Spanish", async () => {
    const { api } = setup(review(), "es");
    await choose("Archivo de productos exportado de Tiendanube");
    await section(/^Suben \(1\)$/);
    api.matchStore.mockRejectedValueOnce(new ApiError(422, "not_a_store_export", "the file is not a products export of the store; columns missing or repeated: SKU"));
    await choose("Archivo de productos exportado de Tiendanube");
    expect(await screen.findByRole("alert")).toHaveTextContent("Este archivo no es la exportación de productos de Tiendanube. Faltan o se repiten estas columnas: SKU.");
    expect(screen.queryByRole("region", { name: /^Suben/ })).not.toBeInTheDocument();
  });

  it("compares the same file again on request", async () => {
    const { api } = setup();
    await choose();
    await userEvent.click(await screen.findByRole("button", { name: "Compare again" }));
    await waitFor(() => expect(api.matchStore).toHaveBeenCalledTimes(2));
  });
});
