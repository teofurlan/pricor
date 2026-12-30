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
    id: "p1", name: "Cinta aisladora", currency: "ARS", unit: "piece", cheapest: ["B"], tie: false,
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
