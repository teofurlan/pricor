import { useState } from "react";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ComparisonApiClient } from "../../shared/api/client";
import type { MatchProposal, SavedComparedProduct } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { candidate, found, suggested } from "./fixtures";
import { ProposalCard } from "./ProposalCard";

const SAVED: SavedComparedProduct = { id: "p9", name: "Cinta", presentations: [] };
const PROPOSAL: MatchProposal = { query: "cinta", total: 2, products: [found("A"), found("B")] };

function makeApi() {
  return {
    suggestCandidates: vi.fn().mockResolvedValue(suggested("A", [candidate("B"), candidate("C")])),
    commentCandidates: vi.fn().mockResolvedValue({ comments: [] }),
    createComparedProduct: vi.fn().mockResolvedValue(SAVED),
  } satisfies Partial<ComparisonApiClient>;
}

/** Keeps what was saved, as the chat does. */
function show(api: ReturnType<typeof makeApi>, proposal = PROPOSAL, onOpen?: (product: SavedComparedProduct) => void) {
  function Chat() {
    const [saved, setSaved] = useState<SavedComparedProduct | null>(null);
    return (
      <ProposalCard api={api as unknown as ComparisonApiClient} proposal={proposal} saved={saved} onSaved={setSaved} onOpen={onOpen} />
    );
  }
  renderWithI18n(<Chat />);
}

const row = (supplier: string) => screen.findByRole("listitem", { name: new RegExp(`^${supplier}:`) });
const click = async (name: string, scope: HTMLElement = document.body) =>
  userEvent.click(await within(scope).findByRole("button", { name }));
const confirmKey = () => screen.findByRole("button", { name: "Confirm" });

describe("ProposalCard", () => {
  it("chooses nothing and asks for nothing until the user picks a row", async () => {
    const api = makeApi();
    show(api);
    expect(screen.getAllByRole("button", { name: "Compare this one" })).toHaveLength(2);
    expect(document.body).toHaveFocus();
    expect(api.suggestCandidates).not.toHaveBeenCalled();
  });

  it("saves only with Confirm, after the user answers and the units are known", async () => {
    const api = makeApi();
    api.suggestCandidates.mockResolvedValue(suggested("A", [candidate("B", { proposed: null }), candidate("C")]));
    const onOpen = vi.fn();
    show(api, PROPOSAL, onOpen);

    await click("Compare this one", await row("A"));
    expect(screen.getByRole("heading", { name: "The same product from other suppliers" })).toHaveFocus();
    expect(api.suggestCandidates).toHaveBeenCalledWith("A", "A-1");
    const same = within(await row("B")).getByRole("button", { name: "It is the same" });
    expect(same).toHaveAttribute("aria-pressed", "false");
    expect(await confirmKey()).toBeDisabled();

    await userEvent.click(same);
    expect(screen.getByText("Say how much the cost of B covers.")).toBeInTheDocument();
    expect(await confirmKey()).toBeDisabled();
    const units = within(await screen.findByRole("group", { name: "B" })).getByLabelText("How much that cost covers");
    await userEvent.type(units, "10");
    await click("It is an equivalent", await row("C"));
    expect(api.createComparedProduct).not.toHaveBeenCalled();
    await userEvent.click(await confirmKey());

    const saved = { description: "Cinta aisladora 20 m", unit: "piece", quantity: "1", equivalent: false };
    expect(api.createComparedProduct).toHaveBeenCalledExactlyOnceWith(
      "Cinta aisladora 20 m",
      [
        { ...saved, supplier: "A", supplier_code: "A-1" },
        { ...saved, supplier: "B", supplier_code: "B-1", quantity: "10" },
        { ...saved, supplier: "C", supplier_code: "C-1", equivalent: true },
      ],
      { supplier: "A", supplier_code: "A-1", version: "v1" },
    );
    expect(await screen.findByText('"Cinta" is now compared.')).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    await click("See the comparison");
    expect(onOpen).toHaveBeenCalledWith(SAVED);
  });

  it("explains that the lists changed and starts again from the rows they have now", async () => {
    const api = makeApi();
    api.createComparedProduct.mockRejectedValueOnce(new ApiError(409, "candidates_changed", "the lists changed"));
    show(api);
    await click("Compare this one", await row("A"));
    await click("It is the same", await row("B"));
    await userEvent.click(await confirmKey());

    expect(await screen.findByRole("alert")).toHaveTextContent("the lists changed");
    expect(screen.getByRole("button", { name: "Search again" })).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument(); // it could only fail again
    expect(within(await row("B")).getByRole("button", { name: "It is the same" })).toBeDisabled();

    api.suggestCandidates.mockResolvedValue(suggested("A", [candidate("B")], "v2"));
    await click("Search again");
    const same = within(await row("B")).getByRole("button", { name: "It is the same" });
    expect(same).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await userEvent.click(same);
    await userEvent.click(await confirmKey());
    expect(api.createComparedProduct.mock.lastCall![2].version).toBe("v2");
  });

  it("keeps the answers when saving fails, to try again", async () => {
    const api = makeApi();
    api.createComparedProduct.mockRejectedValueOnce(new ApiError(500, "server_error", "It failed"));
    show(api);
    await click("Compare this one", await row("A"));
    await click("It is the same", await row("B"));
    await userEvent.click(await confirmKey());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await userEvent.click(await confirmKey());
    expect(await screen.findByText('"Cinta" is now compared.')).toBeInTheDocument();
  });

  it("does not wait for the suggestions of the model", async () => {
    const api = makeApi();
    api.commentCandidates.mockReturnValue(new Promise(() => undefined));
    show(api);
    await click("Compare this one", await row("A"));
    await click("It is the same", await row("B"));
    expect(await confirmKey()).toBeEnabled();
  });

  it("goes back to the first rows and says when there is nothing to pair", async () => {
    const api = makeApi();
    api.suggestCandidates.mockResolvedValue(suggested("A", []));
    show(api);
    await click("Compare this one", await row("A"));
    expect(await screen.findByText(/No similar product was found/)).toHaveTextContent("Compare suppliers");
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    await click("Choose another product");
    await waitFor(() => expect(screen.getByRole("heading", { name: "Rows that may be that product" })).toHaveFocus());
  });

  it("says that there are more rows, and which code names two products", async () => {
    show(makeApi(), { ...PROPOSAL, total: 12, products: [found("A", { repeated_code: true })] });
    expect(screen.getByText(/^1 of 12 are shown/)).toBeInTheDocument();
    expect(await row("A")).toHaveTextContent("Code A-1 is repeated");
    expect(screen.queryByRole("button", { name: "Compare this one" })).not.toBeInTheDocument();
  });
});
