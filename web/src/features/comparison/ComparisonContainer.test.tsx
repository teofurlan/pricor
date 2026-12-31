import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ComparisonApiClient, type SuppliersApiClient } from "../../shared/api/client";
import type { ComparisonTable } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { ComparisonContainer } from "./ComparisonContainer";
import { line, product, rate, table } from "./fixtures";

type Api = ComparisonApiClient & SuppliersApiClient;

function makeApi(data: ComparisonTable, suppliers = ["A", "B"]): Api {
  const saved = { id: "p1", name: "Cinta", presentations: [] };
  return {
    compareProducts: vi.fn().mockResolvedValue(data),
    searchProducts: vi.fn().mockResolvedValue({ total: 0, products: [] }),
    suggestCandidates: vi.fn(),
    commentCandidates: vi.fn(),
    createComparedProduct: vi.fn().mockResolvedValue(saved),
    renameComparedProduct: vi.fn().mockResolvedValue(saved),
    deleteComparedProduct: vi.fn().mockResolvedValue(undefined),
    setPresentation: vi.fn().mockResolvedValue(saved),
    removePresentation: vi.fn().mockResolvedValue(saved),
    listSuppliers: vi.fn().mockResolvedValue(suppliers),
  };
}

function show(api: Api, onUpload = vi.fn()) {
  renderWithI18n(<ComparisonContainer api={api} dataReady onUpload={onUpload} />);
}

const tape = () => product([line("A", "870"), line("B", "855")], { cheapest: ["B"], saving_percent: "1.7" });

async function supplierLine(supplier: string, name = "Cinta aisladora") {
  const row = await screen.findByRole("article", { name });
  return within(row).getByRole("listitem", { name: supplier });
}

async function choose(scope: HTMLElement, action: string) {
  await userEvent.click(within(scope).getByRole("button", { name: /^Actions for/ }));
  await userEvent.click(within(scope).getByRole("menuitem", { name: action }));
}

describe("ComparisonContainer", () => {
  it("shows the net cost per unit of each supplier, the cheapest first with its difference", async () => {
    show(makeApi(table([tape()])));

    const row = await screen.findByRole("article", { name: "Cinta aisladora" });
    const [first, second] = within(row).getAllByRole("listitem");
    expect(first).toHaveAccessibleName("B");
    expect(first).toHaveTextContent("855.00 ARS per unit");
    expect(first).toHaveTextContent("Cheapest");
    expect(first).toHaveTextContent("1.7% less");
    expect(first).toHaveTextContent("List of 12/12/2026");
    expect(first).toHaveTextContent("lista-B.xlsx, row 48");
    expect(second).toHaveTextContent("870.00 ARS per unit");
    expect(second).not.toHaveTextContent("Cheapest");
    expect(screen.getByText(/without VAT/)).toHaveTextContent(/[Ff]reight, minimum orders and payment terms/);
  });

  it("shows how a cost per unit comes from the pack and from another currency", async () => {
    const box = line("A", "80", { unit_cost: "1.6", currency: "USD", comparable_cost: "2480" });
    box.presentation.quantity = "50";
    box.cost!.currency = "USD";
    show(makeApi(table([product([box, line("B", "2500")], { cheapest: ["A"] })], rate())));

    const item = await supplierLine("A");
    expect(item).toHaveTextContent("2,480.00 ARS per unit");
    expect(item).toHaveTextContent("80.00 USD for 50 units");
    expect(item).toHaveTextContent("1.60 USD × 1,550");
  });

  it.each([
    ["equivalent", {}, "Equivalent"],
    ["an old list", { old_list: true }, "List over 30 days old"],
    ["missing", { blockers: ["missing_from_latest_list"] }, "Not in the latest list"],
    ["repeated", { blockers: ["ambiguous_code"], cost: null, repeated_rows: [3, 8] }, "Repeated code"],
    ["to review", { blockers: ["to_review"] }, "To review"],
    ["zero", { blockers: ["zero_cost"] }, "Cost of zero"],
    ["without a rate", { blockers: ["no_exchange_rate"], currency: "USD", comparable_cost: null }, "No exchange rate"],
    ["other units", { blockers: ["units_not_convertible"] }, "Different units"],
  ] as const)("labels a supplier that is %s with words", async (state, more, label) => {
    const item = line("A", "870", more as never);
    if (state === "equivalent") item.presentation.equivalent = true;
    show(makeApi(table([product([item, line("B", "855")])])));

    expect(await supplierLine("A")).toHaveTextContent(label);
  });

  it("says which rows repeat a code", async () => {
    const repeated = line("A", null, { blockers: ["ambiguous_code"], repeated_rows: [3, 8] });
    show(makeApi(table([product([repeated, line("B", "855")])])));

    expect(await supplierLine("A")).toHaveTextContent("Code A-1 is in rows 3 and 8");
  });

  it("marks a tie without a difference", async () => {
    show(makeApi(table([product([line("A", "855"), line("B", "855")], { cheapest: ["A", "B"], tie: true })])));

    expect(await supplierLine("A")).toHaveTextContent("Tied for cheapest");
    expect(await supplierLine("B")).toHaveTextContent("Tied for cheapest");
    expect(screen.queryByText(/less/)).not.toBeInTheDocument();
  });

  it("explains why a product has no cheapest supplier", async () => {
    show(makeApi(table([
      product([line("A", "870")], { id: "p1", name: "Uno" }),
      product([line("A", "870"), line("B", "0", { blockers: ["zero_cost"] })], { id: "p2", name: "Dos" }),
    ])));

    expect(await screen.findByRole("article", { name: "Uno" })).toHaveTextContent("Another supplier is needed to compare");
    expect(screen.getByRole("article", { name: "Dos" })).toHaveTextContent("Two costs that can be compared are needed");
  });

  it("changes what a cost covers, with the description the list has now", async () => {
    const changed = line("A", "870", { blockers: ["to_review"] });
    changed.cost!.description = "Cinta aisladora 10 m";
    const api = makeApi(table([product([changed, line("B", "855")])]));
    show(api);

    const item = await supplierLine("A");
    expect(item).toHaveTextContent("Cinta aisladora 20 m");
    await userEvent.click(within(item).getByRole("button", { name: "Review and confirm" }));
    const quantity = within(item).getByLabelText("How much that cost covers");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "1.000");
    expect(within(item).getByText(/write 1000/)).toBeInTheDocument();
    expect(within(item).getByRole("button", { name: "Confirm" })).toBeDisabled();
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "2,5");
    await userEvent.selectOptions(within(item).getByLabelText("Unit"), "m");
    await userEvent.click(within(item).getByRole("checkbox", { name: /equivalent/ }));
    await userEvent.click(within(item).getByRole("button", { name: "Confirm" }));

    expect(api.setPresentation).toHaveBeenCalledWith("p1", {
      supplier: "A", supplier_code: "A-1", description: "Cinta aisladora 10 m",
      quantity: "2,5", unit: "m", equivalent: true,
    });
    await waitFor(() => expect(api.compareProducts).toHaveBeenCalledTimes(2));
  });

  it("removes one supplier only after confirming", async () => {
    const api = makeApi(table([tape()]));
    show(api);

    const item = await supplierLine("A");
    await choose(item, "Remove from this product");
    expect(api.removePresentation).not.toHaveBeenCalled();
    // A key held after opening the panel must not confirm it.
    expect(within(item).getByRole("group", { name: "Remove from this product" })).toHaveFocus();
    await userEvent.click(within(item).getByRole("button", { name: "Remove supplier" }));

    expect(api.removePresentation).toHaveBeenCalledWith("p1", "A");
    expect(await screen.findByText(/A was removed from/)).toBeInTheDocument();
  });

  it("closes a confirmation with Escape and goes back to the menu that opened it", async () => {
    show(makeApi(table([tape()])));

    const item = await supplierLine("A");
    await choose(item, "Remove from this product");
    await userEvent.keyboard("{Escape}");
    expect(within(item).queryByRole("group")).not.toBeInTheDocument();
    expect(within(item).getByRole("button", { name: /^Actions for/ })).toHaveFocus();
  });

  it("renames and deletes a product", async () => {
    const api = makeApi(table([tape()]));
    show(api);

    const head = () => screen.getByRole("article", { name: "Cinta aisladora" }).querySelector("header")!;
    await screen.findByRole("article", { name: "Cinta aisladora" });
    await choose(head(), "Rename");
    const name = screen.getByLabelText(/New name/);
    await userEvent.clear(name);
    await userEvent.type(name, "Cinta negra");
    await userEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(api.renameComparedProduct).toHaveBeenCalledWith("p1", "Cinta negra");

    await waitFor(() => expect(screen.queryByLabelText(/New name/)).not.toBeInTheDocument());
    await choose(head(), "Delete");
    await userEvent.click(screen.getByRole("button", { name: "Delete product" }));
    expect(api.deleteComparedProduct).toHaveBeenCalledWith("p1");
  });

  it("keeps the panel open and says what failed", async () => {
    const api = makeApi(table([tape()]));
    vi.mocked(api.removePresentation).mockRejectedValue(new ApiError(404, "presentation_not_found", "gone"));
    show(api);

    const item = await supplierLine("A");
    await choose(item, "Remove from this product");
    await userEvent.click(within(item).getByRole("button", { name: "Remove supplier" }));

    expect(await within(item).findByRole("alert")).toBeInTheDocument();
  });

  it("shows the exchange rate in use and changes it", async () => {
    const api = makeApi(table([tape()], rate()));
    show(api);

    const panel = await screen.findByRole("region", { name: "Exchange rate" });
    expect(panel).toHaveTextContent("1 USD = 1,550 ARS");
    expect(panel).toHaveTextContent("official, sell");
    expect(panel).toHaveTextContent("DolarAPI");
    expect(panel).toHaveTextContent("30/12/2026");

    await userEvent.click(within(panel).getByRole("button", { name: "Change" }));
    await userEvent.selectOptions(within(panel).getByLabelText("Rate"), "blue");
    await userEvent.click(within(panel).getByRole("button", { name: "Use this rate" }));
    expect(api.compareProducts).toHaveBeenLastCalledWith({ rate_type: "blue", side: "venta" });
  });

  it("takes a rate typed by the user and keeps it for the next change", async () => {
    const api = makeApi(table([tape()], rate({ snapshot: null, error: "offline" })));
    show(api);

    const panel = await screen.findByRole("region", { name: "Exchange rate" });
    expect(panel).toHaveTextContent("costs in USD are not compared");
    await userEvent.click(within(panel).getByRole("button", { name: "Change" }));
    await userEvent.selectOptions(within(panel).getByLabelText("Rate"), "manual");
    await userEvent.type(within(panel).getByLabelText("ARS per USD"), "1420,50");
    await userEvent.click(within(panel).getByRole("button", { name: "Use this rate" }));
    expect(api.compareProducts).toHaveBeenLastCalledWith({ rate: "1420,50" });

    const item = await supplierLine("A");
    await choose(item, "Remove from this product");
    await userEvent.click(within(item).getByRole("button", { name: "Remove supplier" }));
    await waitFor(() => expect(api.compareProducts).toHaveBeenCalledTimes(3));
    expect(api.compareProducts).toHaveBeenLastCalledWith({ rate: "1420,50" });
  });

  it("has no exchange rate when no cost needs it", async () => {
    show(makeApi(table([tape()])));
    await screen.findByRole("article", { name: "Cinta aisladora" });
    expect(screen.queryByRole("region", { name: "Exchange rate" })).not.toBeInTheDocument();
  });

  it("filters by product, supplier or code from four products on", async () => {
    const names = ["Cinta", "Martillo", "Clavo", "Lámpara"];
    show(makeApi(table(names.map((name, index) => product([line(`S${index}`, "10")], { id: name, name })))));

    const search = await screen.findByRole("searchbox", { name: "Search compared products" });
    await userEvent.type(search, "lampara");
    expect(screen.getAllByRole("article")).toHaveLength(1);
    await userEvent.clear(search);
    await userEvent.type(search, "s1");
    expect(screen.getByRole("article", { name: "Martillo" })).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(1);
    await userEvent.type(search, "zzz");
    expect(screen.getByText(/No compared product matches/)).toBeInTheDocument();
  });

  it("asks for lists of two suppliers before anything can be compared", async () => {
    const onUpload = vi.fn();
    show(makeApi(table([]), ["A"]), onUpload);

    expect(await screen.findByText(/approved lists from at least two suppliers/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Upload a list" }));
    expect(onUpload).toHaveBeenCalled();
  });

  it("says there are no compared products yet", async () => {
    show(makeApi(table([])));
    expect(await screen.findByText("You are not comparing any product yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Upload a list" })).not.toBeInTheDocument();
  });

  it("offers to try again when the table cannot be read", async () => {
    const api = makeApi(table([tape()]));
    vi.mocked(api.compareProducts).mockRejectedValueOnce(new ApiError(500, "internal_error", "boom"));
    show(api);

    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("article", { name: "Cinta aisladora" })).toBeInTheDocument();
  });
});
