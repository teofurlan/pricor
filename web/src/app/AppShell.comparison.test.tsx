import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient } from "../shared/api/client";
import type { ComparedLine, ComparisonTable } from "../shared/api/types";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const line = (supplier: string, cost: string): ComparedLine => ({
  presentation: {
    supplier, supplier_code: `${supplier}-1`, description: "Cinta aisladora 20 m", quantity: "1", unit: "piece", equivalent: false,
  },
  cost: {
    import_id: `import-${supplier}`, file_name: `lista-${supplier}.xlsx`, row_number: 48, listed_at: "2026-12-12T15:00:00Z",
    description: "Cinta aisladora 20 m", unit_cost_net: cost, currency: "ARS",
  },
  repeated_rows: [], unit_cost: cost, currency: "ARS", comparable_cost: cost, old_list: false, blockers: [],
});

const compared: ComparisonTable = {
  exchange_rate: null,
  products: [{
    id: "p1", name: "Cinta aisladora", currency: "ARS", unit: "piece", cheapest: ["B"], tie: false, saving_percent: "1.7",
    suppliers: [line("A", "870"), line("B", "855")],
  }],
};

/** The real client over a server that knows the comparison and nothing else. */
function makeApi() {
  const answers: Record<string, unknown> = {
    "/compared-products": compared,
    "/suppliers": { suppliers: ["A", "B"] },
    "/activity": { imports: [], suppliers: [] },
    "/memories": [],
  };
  const fetchImpl = vi.fn(async (url: RequestInfo | URL) => {
    const body = answers[String(url)];
    return body === undefined
      ? new Response(JSON.stringify({ error: { code: "not_found", message: "gone" } }), { status: 404 })
      : new Response(JSON.stringify(body), { status: 200 });
  });
  return createApiClient(fetchImpl);
}

describe("AppShell comparison view", () => {
  it("goes from the change told on Home to that product, and from the sidebar to the top", async () => {
    const change = {
      import_id: "import-B", supplier: "B", listed_at: "2026-12-12T15:00:00Z", previous_cheapest: ["A"], lost: null, product: compared.products[0],
    };
    const activity = {
      imports: [{ import_id: "import-B", supplier_name: "B", approved_at: "2026-12-12T15:00:00Z", product_count: 1, previous_import: null, changes: null }],
      suppliers: [],
    };
    const api = {
      ...makeApi(),
      activity: async () => activity,
      recentCheapestChanges: async () => ({ exchange_rate: null, changes: [change] }),
    };
    renderWithI18n(<AppShell api={api} />);

    const card = await screen.findByRole("region", { name: "The cheapest supplier changed" });
    expect(card).toHaveTextContent("The cheapest is now B, 1.7% less than the next one.");
    expect(card).toHaveTextContent("It was A. List from B, 12/12/2026.");
    await userEvent.click(within(card).getByRole("button", { name: "Cinta aisladora" }));
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Cinta aisladora" })).toHaveFocus());

    const entries = within(screen.getByRole("navigation"));
    await userEvent.click(entries.getByRole("button", { name: "Home" }));
    await userEvent.click(entries.getByRole("button", { name: "Compare suppliers" }));
    await screen.findByRole("heading", { level: 2, name: "Cinta aisladora" });
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  });

  it("leaves Home as it was when no cheapest supplier changed or it cannot be known", async () => {
    renderWithI18n(<AppShell api={makeApi()} />); // this server answers 404 to the changes
    await screen.findByText("Load your first price list to get started.");
    expect(screen.queryByRole("region", { name: "The cheapest supplier changed" })).not.toBeInTheDocument();
  });

  it("opens from the sidebar and marks its place", async () => {
    renderWithI18n(<AppShell api={makeApi()} />);
    const entry = within(screen.getByRole("navigation")).getByRole("button", { name: "Compare suppliers" });
    await userEvent.click(entry);

    expect(await screen.findByRole("article", { name: "Cinta aisladora" })).toBeInTheDocument();
    expect(entry).toHaveAttribute("aria-current", "page");
  });

  it("asks for the import of a cost, and says when it is not there any more", async () => {
    const api = makeApi();
    const getImport = vi.spyOn(api, "getImport").mockRejectedValue(new ApiError(404, "not_found", "gone"));
    renderWithI18n(<AppShell api={api} />);
    await userEvent.click(within(screen.getByRole("navigation")).getByRole("button", { name: "Compare suppliers" }));
    await userEvent.click(await screen.findByRole("button", { name: "lista-A.xlsx, row 48" }));

    await waitFor(() => expect(getImport).toHaveBeenCalledWith("import-A"));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("is not offered by a client that cannot compare", () => {
    const { compareProducts: _, ...api } = makeApi();
    renderWithI18n(<AppShell api={api as ReturnType<typeof makeApi>} />);
    expect(screen.queryByRole("button", { name: "Compare suppliers" })).not.toBeInTheDocument();
  });
});
