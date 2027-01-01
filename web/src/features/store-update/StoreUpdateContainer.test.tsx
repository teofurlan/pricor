import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import type { StoreItem, StoreItemId, StoreMatchedPair, StoreReview } from "../../shared/api/types";
import { setStoredCsvDelimiter } from "../../shared/lib/csvDelimiter";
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
    matched, unmatched_rows: [], unmatched_items: [], missing_links: [],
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
  const api = {
    matchStore: vi.fn(() => (answer instanceof Error ? Promise.reject(answer) : Promise.resolve(answer))),
    linkStoreItems: vi.fn((_id: string, _code: string, _items: StoreItemId[]) => Promise.resolve()),
    updateStore: vi.fn((_id: string, _file: File, _prices: Record<number, string>) => Promise.resolve({ blob: new Blob(["x"]), fileName: "pricor-norte-s1-tiendanube.csv" })),
  };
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
    expect(screen.getByText(/fixed when you approved/)).toBeInTheDocument();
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
    expect(screen.queryByText(/able to approve/)).not.toBeInTheDocument();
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

describe("linking by hand", () => {
  const size = (value: string, row_number: number) => item({ row_number, url_id: "remera", name: "Remera", sku: "", variant: [{ property: "Talle", value }] });
  const [small, large] = [size("S", 10), size("L", 11)];
  const pinza = item({ row_number: 12, url_id: "pinza", name: "Pinza", sku: "" });
  const gorra = item({ row_number: 13, url_id: "gorra", name: "Gorra de camión", sku: "G1" });
  const listRow = (code: string, row_number: number) => ({ ...row(code), row_number });
  const loose = (items: StoreItem[]) => items.map((entry) => ({ item: entry, reason: "no_code" as const }));
  const unlinked = () => review({
    matched: [pair("G1", { item: gorra, row: listRow("G1", 4) })],
    unmatched_rows: [
      { row: listRow("X", 5), reason: "not_in_store", candidates: [] },
      { row: listRow("Y", 6), reason: "several_store_items", candidates: [small, large] },
    ],
    unmatched_items: loose([small, large, pinza]),
  });
  const linkedPair = (code: string, entry: StoreItem) => pair(code, { item: entry, row: listRow(code, 5), matched_by: ["link"] });
  const editor = () => within(screen.getByRole("group", { name: /^Products for/ }));
  const open = async (code: string) => userEvent.click(await screen.findByRole("button", { name: `Link by hand ${code}` }));

  it("searches the store's products, saves several and compares again", async () => {
    const { api } = setup(unlinked());
    await choose();
    await open("X");
    expect(editor().getByRole("searchbox")).toHaveFocus();
    expect(editor().queryByRole("checkbox")).not.toBeInTheDocument();
    expect(editor().getByRole("button", { name: "Save link" })).toBeDisabled();

    await userEvent.type(editor().getByRole("searchbox"), "talle remera");
    await userEvent.click(editor().getByRole("checkbox", { name: /Talle: S/ }));
    await userEvent.clear(editor().getByRole("searchbox"));
    await userEvent.type(editor().getByRole("searchbox"), "pinza");
    expect(editor().getByRole("checkbox", { name: /Talle: S/ })).toBeChecked(); // still in view
    await userEvent.click(editor().getByRole("checkbox", { name: /Pinza/ }));

    api.matchStore.mockResolvedValueOnce(review({ matched: [linkedPair("X", small), linkedPair("X", pinza)] }));
    await userEvent.click(editor().getByRole("button", { name: "Save link" }));
    expect(api.linkStoreItems).toHaveBeenCalledWith("s1", "X", [small, pinza]);
    expect(await screen.findByText("Link saved for X.")).toHaveFocus();
    expect(api.matchStore).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("group", { name: /^Products for/ })).not.toBeInTheDocument();
    expect(within(await section(/^Going up \(2\)$/)).getAllByText("Linked by hand")).toHaveLength(2);
  });

  it("offers first the products the code points to, and warns about one that goes with another code", async () => {
    setup(unlinked());
    await choose();
    await open("Y");
    expect(editor().getAllByRole("checkbox")).toHaveLength(2);
    await userEvent.type(editor().getByRole("searchbox"), "camion");
    expect(editor().getByRole("listitem")).toHaveTextContent("Goes with G1 today");
    await userEvent.click(editor().getByRole("checkbox", { name: /Gorra/ }));
    expect(editor().getByRole("checkbox", { name: /Gorra/ }).closest("li")).toHaveTextContent("It will no longer go with G1");
    await userEvent.click(editor().getByRole("checkbox", { name: /Gorra/ }));
    await userEvent.clear(editor().getByRole("searchbox"));
    await userEvent.type(editor().getByRole("searchbox"), "zzz");
    expect(editor().getByText("No product in your store matches “zzz”.")).toBeInTheDocument();
  });

  it("changes or removes a link", async () => {
    const { api } = setup(review({ matched: [linkedPair("X", small), linkedPair("X", large)], unmatched_items: loose([pinza]) }));
    await choose();
    await userEvent.click((await screen.findAllByRole("button", { name: "Change link X" }))[0]);
    expect(editor().getAllByRole("checkbox", { checked: true })).toHaveLength(2);
    await userEvent.click(editor().getByRole("checkbox", { name: /Talle: L/ }));
    await userEvent.click(editor().getByRole("button", { name: "Save link" }));
    expect(api.linkStoreItems).toHaveBeenLastCalledWith("s1", "X", [small]);

    await screen.findByText("Link saved for X.");
    await userEvent.click(screen.getAllByRole("button", { name: "Change link X" })[0]);
    await userEvent.click(editor().getByRole("button", { name: "Remove link" }));
    expect(api.linkStoreItems).toHaveBeenLastCalledWith("s1", "X", []);
    expect(await screen.findByText("Link removed for X. It is matched by its code again.")).toBeInTheDocument();
  });

  it("keeps what was chosen when saving fails, and Escape gives the focus back", async () => {
    const { api } = setup(unlinked());
    await choose();
    await open("Y");
    await userEvent.click(editor().getByRole("checkbox", { name: /Talle: S/ }));
    api.linkStoreItems.mockRejectedValueOnce(new ApiError(0, "network_error", "The Pricor server cannot be reached."));
    await userEvent.click(editor().getByRole("button", { name: "Save link" }));
    expect(await editor().findByRole("alert")).toBeInTheDocument();
    expect(editor().getByRole("checkbox", { name: /Talle: S/ })).toBeChecked();
    expect(api.matchStore).toHaveBeenCalledTimes(1);

    await userEvent.type(editor().getByRole("searchbox"), "{Escape}");
    expect(screen.queryByRole("group", { name: /^Products for/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Link by hand Y" })).toHaveFocus();
  });

  it("says when a linked product left the store, and lets the user drop that link", async () => {
    const { api } = setup(review({
      matched: [linkedPair("X", small)],
      unmatched_rows: [
        { row: listRow("W", 7), reason: "link_not_in_store", candidates: [] },
        { row: listRow("V", 8), reason: "linked_to_another_code", candidates: [small] },
      ],
      unmatched_items: [{ item: pinza, reason: "linked_code_not_in_list" }],
      missing_links: [
        { supplier_code: "W", url_id: "martillo", variant: [] },
        { supplier_code: "X", url_id: "remera", variant: [{ property: "Talle", value: "L" }] },
      ],
    }));
    await choose();
    expect(await section(/^Going up/)).toHaveTextContent("Another linked product is no longer in the store: remera (Talle: L)");
    const rows = await section(/^Rows of the list without a match/);
    expect(rows).toHaveTextContent("The linked product is no longer in the store: martillo");
    expect(rows).toHaveTextContent("The product with this code is linked by hand to another one: Remera (Talle: S)");
    expect(await section(/^Store products without a match/)).toHaveTextContent("Linked by hand to a code that is not in this list");

    await open("W");
    await userEvent.click(editor().getByRole("button", { name: "Remove link" }));
    expect(api.linkStoreItems).toHaveBeenCalledWith("s1", "W", []);
  });

  it("does not offer a link for a code that several rows share", async () => {
    setup(review({
      matched: [pair("R", { row: listRow("R", 3) })],
      unmatched_rows: [{ row: listRow("r", 9), reason: "not_in_store", candidates: [] }],
    }));
    await choose();
    expect(await section(/^Rows of the list without a match/)).toHaveTextContent("This code is on several rows of the list, so it cannot be linked.");
    expect(screen.queryByRole("button", { name: /^Link by hand/ })).not.toBeInTheDocument();
  });
});

describe("the file for the store", () => {
  const change = (code: string, row_number: number, overrides: Partial<StoreMatchedPair> = {}) =>
    pair(code, { item: item({ row_number, sku: code, name: `Tienda ${code}` }), row: { ...row(code), row_number }, ...overrides });
  const mixed = () => review({
    matched: [
      change("A", 2),
      change("B", 3, { status: "down", new_price: "900.00" }),
      change("C", 4, { large_change: true, new_price: "2000.00" }),
      change("D", 5, { status: "new", new_price: "50.00" }),
      change("E", 6, { status: "same", new_price: "1000.00", barcode_differs: true }),
      change("F", 7, { status: "no_price", new_price: null, no_price_reason: "no_cost" }),
    ],
  });
  let saved: Array<{ name: string; blob: Blob }>;
  beforeEach(() => {
    saved = [];
    let last: Blob;
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn((blob: Blob) => { last = blob; return "blob:x"; }), revokeObjectURL: vi.fn() }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push({ name: this.download, blob: last }); });
  });
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  const panel = () => section(/^File for Tiendanube$/);
  const download = async () => userEvent.click(within(await panel()).getByRole("button", { name: "Download the file" }));
  const tick = (code: string, region: HTMLElement) => userEvent.click(within(region).getByRole("checkbox", { name: `Include ${code} Tienda ${code}` }));

  it("carries every change except the ones to review, until they are ticked", async () => {
    const { api } = setup(mixed());
    await choose();
    expect(await panel()).toHaveTextContent("New prices in the file: 3 of 4");
    expect(await panel()).toHaveTextContent("To review and not included: 1");
    await download();
    expect(api.updateStore).toHaveBeenLastCalledWith("s1", file, { 2: "1200.00", 3: "900.00", 5: "50.00" });
    expect(saved.map(({ name }) => name)).toEqual(["pricor-norte-s1-tiendanube.csv"]);

    await tick("C", await section(/^To review/));
    await tick("A", await section(/^Going up/));
    expect(within(await section(/^Going up/)).getByRole("checkbox", { name: "Include C Tienda C" })).toBeChecked(); // the same choice in both tables
    expect(await panel()).not.toHaveTextContent("To review and not included");
    await download();
    expect(api.updateStore).toHaveBeenLastCalledWith("s1", file, { 3: "900.00", 4: "2000.00", 5: "50.00" });
  });

  it("offers no choice for a product whose price does not change", async () => {
    setup(mixed());
    await choose();
    expect(within(await section(/^No change/)).queryByRole("checkbox")).not.toBeInTheDocument();
    expect(within(await section(/^Matched, without/)).queryByRole("checkbox")).not.toBeInTheDocument();
    expect(within(await section(/^To review \(2\)$/)).getAllByRole("checkbox")).toHaveLength(1);
  });

  it("includes or leaves out everything to review at once", async () => {
    setup(mixed());
    await choose();
    const toReview = within(await section(/^To review/));
    await userEvent.click(toReview.getByRole("button", { name: "Include all in this group" }));
    expect(await panel()).toHaveTextContent("New prices in the file: 4 of 4");
    await userEvent.click(toReview.getByRole("button", { name: "Leave out all in this group" }));
    expect(await panel()).toHaveTextContent("New prices in the file: 3 of 4");
  });

  it("forgets a choice when comparing again gives another price", async () => {
    const { api } = setup(mixed());
    await choose();
    await tick("C", await section(/^To review/));
    await tick("A", await section(/^Going up/));
    api.matchStore.mockResolvedValueOnce(review({ matched: [change("A", 2), change("C", 4, { large_change: true, new_price: "2500.00" })] }));
    await userEvent.click(screen.getByRole("button", { name: "Compare again" }));
    await waitFor(async () => expect(await panel()).toHaveTextContent("New prices in the file: 0 of 2"));
    expect(within(await panel()).getByRole("button", { name: "Download the file" })).toBeDisabled();
  });

  it("says how to import it without duplicating products or overwriting live stock", async () => {
    setup(mixed());
    await choose();
    expect(await panel()).toHaveTextContent("Modificar productos ya existentes");
    expect(await panel()).toHaveTextContent("Stock column is left empty");
  });

  it("is not offered when nothing changes", async () => {
    setup(review({ matched: [pair("R1", { status: "same" })] }));
    await choose();
    await section(/^Prices in your store$/);
    expect(screen.queryByRole("region", { name: "File for Tiendanube" })).not.toBeInTheDocument();
  });

  it("explains in Spanish why the file was refused", async () => {
    const { api } = setup(mixed(), "es");
    await choose("Archivo de productos exportado de Tiendanube");
    const spanish = within(await section(/^Archivo para Tiendanube$/));
    api.updateStore.mockRejectedValueOnce(new ApiError(409, "store_review_changed", "the new price of row 2 is not the one you reviewed; compare again"));
    await userEvent.click(spanish.getByRole("button", { name: "Descargar el archivo" }));
    expect(await spanish.findByRole("alert")).toHaveTextContent("Los precios cambiaron desde que los revisaste. Compará de nuevo y revisalos antes de descargar el archivo.");
    expect(saved).toEqual([]);
  });

  it("downloads the rows without a match with their reason", async () => {
    setup(review({ unmatched_rows: [
      { row: { ...row("00123", "=Caño; 1/2"), row_number: 8, barcode: "779" }, reason: "not_in_store", candidates: [] },
      { row: { ...row("Y"), row_number: 9 }, reason: "several_store_items", candidates: [item({ name: "Gorra" }), item({ name: "Media" })] },
    ] }));
    await choose();
    await userEvent.click(within(await section(/^Rows of the list without a match/)).getByRole("button", { name: "Download all the rows without a match (CSV)" }));
    expect(saved[0].name).toBe("pricor-norte-s1-unmatched.csv");
    const bytes = new Uint8Array(await saved[0].blob.arrayBuffer());
    expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf]); // Excel needs it to read the accents
    expect(new TextDecoder().decode(bytes)).toBe([
      "Row,Code,Barcode,Description,Net cost,Currency,Reason",
      "8,00123,779,'=Caño; 1/2,800.00,ARS,No product in the store has this code",
      '9,Y,,Producto Y,800.00,ARS,"Several store products have it: Gorra, Media"',
      "",
    ].join("\r\n"));
  });

  it("writes the cost with a decimal comma when the separator is the semicolon", async () => {
    setStoredCsvDelimiter("semicolon");
    try {
      setup(review({ unmatched_rows: [
        { row: { ...row("1.5", "Cable 2.5 mm"), row_number: 8 }, reason: "not_in_store", candidates: [] },
      ] }));
      await choose();
      await userEvent.click(within(await section(/^Rows of the list without a match/)).getByRole("button", { name: "Download all the rows without a match (CSV)" }));
      expect((await saved[0].blob.text()).split("\r\n")[1]).toBe("8;1.5;;Cable 2.5 mm;800,00;ARS;No product in the store has this code");
    } finally {
      setStoredCsvDelimiter("comma");
    }
  });
});
