import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CheapestChange, ComparisonBlocker, ComparisonRate } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { CheapestNotice } from "./CheapestNotice";
import { cheapestChange, line, product, rate } from "./fixtures";

function show(changes: CheapestChange[], exchange_rate: ComparisonRate | null = null) {
  const cheapestChanges = vi.fn().mockResolvedValue({ exchange_rate, changes });
  const result = renderWithI18n(<CheapestNotice api={{ cheapestChanges }} sessionId="s1" />, "es");
  return { ...result, cheapestChanges };
}

const items = async () => within(await screen.findByRole("region", { name: "Con esta lista cambia el más barato" })).getAllByRole("listitem");

describe("CheapestNotice", () => {
  it("names the new cheapest supplier, how much less it costs and who was before", async () => {
    show([cheapestChange()]);
    const [item] = await items();
    expect(item).toHaveTextContent("Cinta aisladora");
    expect(item).toHaveTextContent("El más barato pasa a ser Beta, 1,7 % menos que el siguiente.");
    expect(item).toHaveTextContent("Antes era Alfa.");
  });

  it("says who was tied, and who is tied now", async () => {
    const tied = product([line("Alfa", "870"), line("Beta", "870")], { cheapest: ["Alfa", "Beta"], tie: true });
    show([cheapestChange({ product: tied }), cheapestChange({ previous_cheapest: ["Alfa", "Beta"], product: product([], { id: "p2", cheapest: ["Beta"] }) })]);
    const [first, second] = await items();
    expect(first).toHaveTextContent("Alfa y Beta quedan empatados como los más baratos.");
    expect(second).toHaveTextContent("Antes empataban Alfa y Beta.");
  });

  it("adds nothing about before when nobody was the cheapest", async () => {
    show([cheapestChange({ previous_cheapest: [] })]);
    expect((await items())[0]).not.toHaveTextContent("Antes");
  });

  it.each<[ComparisonBlocker, string]>([
    ["missing_from_latest_list", "el producto no está en su última lista"],
    ["to_review", "hay que revisar si es el mismo producto"],
    ["ambiguous_code", "su código está repetido"],
  ])("gives the reason instead of a price change: %s", async (blocker, reason) => {
    show([cheapestChange({ previous_cheapest: ["Beta"], lost: { supplier: "Beta", blockers: [blocker] }, product: product([]) })]);
    const [item] = await items();
    expect(item).toHaveTextContent("Ya no hay un proveedor más barato.");
    expect(item).toHaveTextContent(reason);
    expect(item).not.toHaveTextContent("Antes");
  });

  it("starts with five products and shows the rest on request", async () => {
    show(Array.from({ length: 7 }, (_, index) => cheapestChange({ product: product([], { id: `p${index}`, cheapest: ["Beta"] }) })));
    expect(await items()).toHaveLength(5);
    await userEvent.click(screen.getByRole("button", { name: "Mostrar los 7" }));
    expect(await items()).toHaveLength(7);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("is silent when nothing changes", async () => {
    const { container, cheapestChanges } = show([]);
    await waitFor(() => expect(cheapestChanges).toHaveBeenCalledWith("s1"));
    expect(container).toBeEmptyDOMElement();
  });

  it("says that dollar costs were not compared without a rate, and when the check failed", async () => {
    const { unmount } = show([], rate({ error: "unavailable", snapshot: null }));
    expect(await screen.findByText(/no hay una cotización, así que los costos en USD no se comparan/)).toBeInTheDocument();
    unmount();
    renderWithI18n(<CheapestNotice api={{ cheapestChanges: () => Promise.reject(new Error("down")) }} sessionId="s1" />, "es");
    expect(await screen.findByText("No se pudo revisar si esta lista cambia el proveedor más barato.")).toBeInTheDocument();
  });
});
