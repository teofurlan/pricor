import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ComparisonApiClient, type SuppliersApiClient } from "../../shared/api/client";
import type { CandidateComments, ComparedProduct } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { ComparisonContainer } from "./ComparisonContainer";
import { candidate, comment, found, line, product, table } from "./fixtures";

type Api = ComparisonApiClient & SuppliersApiClient;

function makeApi(products: ComparedProduct[] = [], suppliers = ["A", "B", "C"]): Api {
  const saved = { id: "p9", name: "Cinta", presentations: [] };
  return {
    compareProducts: vi.fn().mockResolvedValue(table(products)),
    searchProducts: vi.fn().mockResolvedValue({ total: 1, products: [found("A")] }),
    suggestCandidates: vi.fn().mockResolvedValue({ product: found("A"), candidates: [candidate("B"), candidate("C")] }),
    commentCandidates: vi.fn().mockResolvedValue({ comments: [] }),
    createComparedProduct: vi.fn().mockResolvedValue(saved),
    renameComparedProduct: vi.fn(),
    deleteComparedProduct: vi.fn(),
    setPresentation: vi.fn().mockResolvedValue(saved),
    removePresentation: vi.fn(),
    listSuppliers: vi.fn().mockResolvedValue(suppliers),
  };
}

const show = (api: Api) => renderWithI18n(<ComparisonContainer api={api} dataReady onUpload={vi.fn()} />);
const click = async (name: string | RegExp, scope: HTMLElement = document.body) =>
  userEvent.click(await within(scope).findByRole("button", { name }));
const row = (supplier: string) => screen.findByRole("listitem", { name: new RegExp(`^${supplier}:`) });
const chosen = (supplier: string) => screen.findByRole("group", { name: supplier });

/** Opens the flow and takes the first row that "cinta" finds. */
async function chooseFirst(api: Api) {
  show(api);
  await click("Add a product");
  await userEvent.type(screen.getByRole("searchbox"), "cinta");
  await click("Compare this one");
}

describe("adding a compared product", () => {
  it("goes from a search to a saved product, with nothing chosen beforehand", async () => {
    const api = makeApi();
    await chooseFirst(api);

    expect(api.searchProducts).toHaveBeenCalledTimes(1); // typing waits, it does not ask per letter
    expect(api.searchProducts).toHaveBeenCalledWith("cinta", undefined);
    expect(api.suggestCandidates).toHaveBeenCalledWith("A", "A-1");
    const same = within(await row("B")).getByRole("button", { name: "It is the same" });
    expect(same).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "Save the comparison" })).toBeDisabled();
    expect(screen.getByText("Choose the product of at least one more supplier.")).toBeInTheDocument();

    await userEvent.click(same);
    expect(same).toHaveAttribute("aria-pressed", "true");
    await click("It is an equivalent", await row("C"));
    const quantity = within(await chosen("C")).getByLabelText("How much that cost covers");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "50");
    const name = screen.getByLabelText("Name of the product");
    expect(name).toHaveValue("Cinta aisladora 20 m");
    await userEvent.clear(name);
    await userEvent.type(name, "Cinta");
    await click("Save the comparison");

    const row1 = { description: "Cinta aisladora 20 m", unit: "piece", quantity: "1", equivalent: false };
    expect(api.createComparedProduct).toHaveBeenCalledWith("Cinta", [
      { ...row1, supplier: "A", supplier_code: "A-1" },
      { ...row1, supplier: "B", supplier_code: "B-1" },
      { ...row1, supplier: "C", supplier_code: "C-1", quantity: "50", equivalent: true },
    ]);
    expect(await screen.findByText('"Cinta" is now compared.')).toBeInTheDocument();
    expect(api.compareProducts).toHaveBeenCalledTimes(2);
  });

  it("asks for the units when the row does not say them, and refuses 1.000", async () => {
    const api = makeApi();
    vi.mocked(api.suggestCandidates).mockResolvedValue({ product: found("A"), candidates: [candidate("B", { proposed: null })] });
    await chooseFirst(api);
    await click("It is the same", await row("B"));

    const quantity = within(await chosen("B")).getByLabelText("How much that cost covers");
    expect(quantity).toHaveValue("");
    const save = screen.getByRole("button", { name: "Save the comparison" });
    expect(save).toBeDisabled();
    expect(screen.getByText("Say how much the cost of B covers.")).toBeInTheDocument();
    await userEvent.type(quantity, "1.000");
    expect(save).toBeDisabled();
    await userEvent.clear(quantity);
    await click("It covers 1 unit", await chosen("B"));
    expect(quantity).toHaveValue("1");
    expect(quantity).toHaveFocus();
    expect(save).toBeEnabled();
  });

  it("shows why a row was suggested and what differs", async () => {
    const api = makeApi();
    vi.mocked(api.suggestCandidates).mockResolvedValue({
      product: found("A"),
      candidates: [candidate("B", { reasons: ["barcode"], differences: { product: ["20 m"], candidate: ["10 m", "50 u"] } })],
    });
    await chooseFirst(api);

    expect(await row("B")).toHaveTextContent("Same barcode");
    expect(await row("B")).toHaveTextContent("This row says 10 m, 50 units. The one from A says 20 m.");
  });

  it("shows the candidates at once and adds what the model suggests when it answers", async () => {
    const api = makeApi();
    let answer = (_: CandidateComments) => {};
    vi.mocked(api.commentCandidates).mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    await chooseFirst(api);

    const same = within(await row("B")).getByRole("button", { name: "It is the same" });
    expect(screen.getByText("Looking for more differences")).toBeInTheDocument();
    expect(screen.getByText(/An AI model in the cloud reads these descriptions/)).toBeInTheDocument();
    await userEvent.click(same); // nobody has to wait for it

    answer({ comments: [comment("B", [{ kind: "brand", product: "Acme", candidate: "Otra" }, { kind: "colour", product: "roja", candidate: "azul" }])] });
    expect(await screen.findByText("It suggested differences in 1 row.")).toBeInTheDocument();
    expect(await row("B")).toHaveTextContent(
      "AI suggestion Brand: this row says Otra, the one from A says Acme. Color: this row says azul, the one from A says roja.",
    );
    expect(await row("C")).not.toHaveTextContent("AI suggestion");
    expect(same).toHaveAttribute("aria-pressed", "true"); // a suggestion chooses nothing
    expect(api.commentCandidates).toHaveBeenCalledTimes(1);
    expect(api.commentCandidates).toHaveBeenCalledWith("A", "A-1");
  });

  it("does not take the silence of the model for a confirmation", async () => {
    await chooseFirst(makeApi());

    expect(await screen.findByText("It suggested no other difference. That does not confirm that they are the same product.")).toBeInTheDocument();
  });

  it("says so when the model is not available, and the candidates stay", async () => {
    const api = makeApi();
    vi.mocked(api.commentCandidates).mockRejectedValue(new ApiError(503, "model_unavailable", "down"));
    await chooseFirst(api);

    expect(await screen.findByText(/The AI suggestions are not available/)).toBeInTheDocument();
    expect(within(await row("B")).getByRole("button", { name: "It is the same" })).toBeEnabled();
  });

  it("explains a repeated code instead of letting it be chosen", async () => {
    const api = makeApi();
    vi.mocked(api.searchProducts).mockResolvedValue({ total: 1, products: [found("A", { repeated_code: true })] });
    show(api);
    await click("Add a product");
    await userEvent.type(screen.getByRole("searchbox"), "cinta");

    expect(await row("A")).toHaveTextContent("Code A-1 is repeated in this list");
    expect(within(await row("A")).queryByRole("button")).not.toBeInTheDocument();
  });

  it("finds a supplier's row by hand when nothing was suggested", async () => {
    const api = makeApi();
    vi.mocked(api.suggestCandidates).mockResolvedValue({ product: found("A"), candidates: [] });
    await chooseFirst(api);

    expect(await screen.findByText(/No similar product was found/)).toBeInTheDocument();
    expect(api.commentCandidates).not.toHaveBeenCalled();
    vi.mocked(api.searchProducts).mockResolvedValue({ total: 30, products: [found("C")] });
    await userEvent.selectOptions(screen.getByLabelText("Supplier"), "C");
    await userEvent.type(screen.getByRole("searchbox"), "20 m");
    await click("It is the same", await row("C"));

    expect(api.searchProducts).toHaveBeenLastCalledWith("20 m", "C");
    expect(screen.getByText("Showing 1 of 30. Add a word to narrow it down.")).toBeInTheDocument();
    expect(await chosen("C")).toBeInTheDocument();
  });

  it("keeps one row per supplier and takes it back when pressed again", async () => {
    const api = makeApi();
    const other = candidate("B", { supplier_code: "B-2", cost: { ...candidate("B").cost, row_number: 9, description: "Cinta negra" } });
    vi.mocked(api.suggestCandidates).mockResolvedValue({ product: found("A"), candidates: [candidate("B"), other] });
    await chooseFirst(api);
    const [first, second] = await screen.findAllByRole("listitem", { name: /^B:/ });

    await click("It is the same", first);
    await click("It is the same", second);
    expect(within(first).getByRole("button", { name: "It is the same" })).toHaveAttribute("aria-pressed", "false");
    expect(await chosen("B")).toHaveTextContent("Cinta negra");
    await click("It is the same", second);
    expect(screen.queryByRole("group", { name: "B" })).not.toBeInTheDocument();
  });

  it("keeps what was chosen when it cannot be saved", async () => {
    const api = makeApi();
    vi.mocked(api.createComparedProduct).mockRejectedValue(new ApiError(500, "internal_error", "boom"));
    await chooseFirst(api);
    await click("It is the same", await row("B"));
    await click("Save the comparison");

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(await chosen("B")).toBeInTheDocument();
  });

  it("offers to try again when the search or the suggestions fail", async () => {
    const api = makeApi();
    vi.mocked(api.searchProducts).mockRejectedValueOnce(new ApiError(500, "internal_error", "boom"));
    vi.mocked(api.suggestCandidates).mockRejectedValueOnce(new ApiError(500, "internal_error", "boom"));
    show(api);
    await click("Add a product");
    await userEvent.type(screen.getByRole("searchbox"), "cinta");
    await click("Try again");
    await click("Compare this one");
    await click("Try again");
    expect(await row("B")).toBeInTheDocument();
  });

  it("leaves without saving and goes back to the key that opened it", async () => {
    const api = makeApi([product([line("A", "870"), line("B", "855")])]);
    show(api);
    await click("Add a product");
    expect(screen.getByRole("searchbox")).toHaveFocus();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
    await click("Cancel");

    expect(screen.getByRole("button", { name: "Add a product" })).toHaveFocus();
    expect(screen.getByRole("article")).toBeInTheDocument();
    expect(api.createComparedProduct).not.toHaveBeenCalled();
  });

  it("adds another supplier to a product that is already compared", async () => {
    const api = makeApi([product([line("A", "870"), line("B", "855")])]);
    show(api);
    await click("Actions for Cinta aisladora");
    await userEvent.click(screen.getByRole("menuitem", { name: "Add a supplier" }));

    // B is already there, so only C is offered.
    await click("It is an equivalent", await row("C"));
    expect(screen.queryByRole("listitem", { name: /^B:/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Name of the product")).not.toBeInTheDocument();
    await click("Save the supplier");

    expect(api.setPresentation).toHaveBeenCalledWith("p1", {
      supplier: "C", supplier_code: "C-1", description: "Cinta aisladora 20 m", quantity: "1", unit: "piece", equivalent: true,
    });
  });

  it("does not offer another supplier when all of them are there", async () => {
    show(makeApi([product([line("A", "870"), line("B", "855")])], ["A", "B"]));
    await click("Actions for Cinta aisladora");
    expect(screen.queryByRole("menuitem", { name: "Add a supplier" })).not.toBeInTheDocument();
  });

  it("chooses another row for a supplier whose code is repeated", async () => {
    const repeated = line("B", null, { blockers: ["ambiguous_code"], repeated_rows: [3, 8] });
    const api = makeApi([product([line("A", "870"), repeated])]);
    vi.mocked(api.suggestCandidates).mockResolvedValue({ product: found("A"), candidates: [candidate("B", { supplier_code: "B-7" }), candidate("C")] });
    show(api);
    await click("Choose another row");

    expect(api.suggestCandidates).toHaveBeenCalledWith("A", "A-1");
    await click("It is the same", await row("B"));
    expect(screen.queryByRole("listitem", { name: /^C:/ })).not.toBeInTheDocument();
    await click("Save the supplier");
    await waitFor(() => expect(api.setPresentation).toHaveBeenCalledWith("p1", expect.objectContaining({ supplier: "B", supplier_code: "B-7" })));
  });
});

describe("the row of the list behind a cost", () => {
  it("opens from the cost, unless an import in progress would be lost", async () => {
    const api = makeApi([product([line("A", "870"), line("B", "855")])]);
    const onOpenRow = vi.fn();
    const view = renderWithI18n(
      <ComparisonContainer api={api} dataReady onUpload={vi.fn()} canOpenRow={(cost) => cost.import_id === "import-A"} onOpenRow={onOpenRow} />,
    );
    await click("lista-A.xlsx, row 48");

    expect(onOpenRow).toHaveBeenCalledWith(expect.objectContaining({ import_id: "import-A", row_number: 48 }), "A-1", "A");
    expect(screen.queryByRole("button", { name: "lista-B.xlsx, row 48" })).not.toBeInTheDocument();
    expect(screen.getByText("lista-B.xlsx, row 48", { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/Finish or discard the list you are importing/)).toBeInTheDocument();
    view.unmount();
  });

  it("says when the list could not be opened", async () => {
    renderWithI18n(
      <ComparisonContainer
        api={makeApi([product([line("A", "870")])])}
        dataReady
        onUpload={vi.fn()}
        openError={new ApiError(500, "internal_error", "boom")}
      />,
    );
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
