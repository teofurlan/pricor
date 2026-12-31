import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import type { ComparedLine, ComparisonTable, FoundProduct } from "../shared/api/types";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const found = (supplier: string, cost: string): FoundProduct => ({
  supplier,
  supplier_code: `${supplier}-1`,
  cost: {
    import_id: `import-${supplier}`, file_name: `lista-${supplier}.xlsx`, row_number: 48, listed_at: "2026-12-12T15:00:00Z",
    description: "Cinta aisladora 20 m", unit_cost_net: cost, currency: "ARS",
  },
  proposed: { quantity: "1", unit: "piece" },
});

const line = (supplier: string, cost: string): ComparedLine => ({
  presentation: {
    supplier, supplier_code: `${supplier}-1`, description: "Cinta aisladora 20 m", quantity: "1", unit: "piece", equivalent: false,
  },
  cost: found(supplier, cost).cost,
  repeated_rows: [], unit_cost: cost, currency: "ARS", comparable_cost: cost, old_list: false, blockers: [],
});

const SAVED: ComparisonTable = {
  exchange_rate: null,
  products: [{
    id: "p9", name: "Cinta", currency: "ARS", unit: "piece", cheapest: ["B"], tie: false, saving_percent: "1.7",
    suppliers: [line("A", "870"), line("B", "855")],
  }],
};

/** The real client over a server with rows to compare. It writes down every request that is not a read. */
function makeServer() {
  const writes: string[] = [];
  let compared: ComparisonTable = { exchange_rate: null, products: [] };
  const proposal = { query: "cinta", total: 1, products: [{ ...found("A", "870"), repeated_code: false }] };
  const fetchImpl = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const path = String(url).split("?")[0];
    const method = init?.method ?? "GET";
    if (method !== "GET") writes.push(`${method} ${path}`);
    const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path === "/compared-products" && method === "POST") {
      compared = SAVED;
      return reply({ id: "p9", name: "Cinta", presentations: [] }, 201);
    }
    const answers: Record<string, unknown> = {
      "/compared-products": compared,
      "/compared-products/candidates": {
        version: "v1",
        product: found("A", "870"),
        candidates: [{ ...found("B", "855"), reasons: ["text"], differences: { product: [], candidate: [] } }],
      },
      "/compared-products/candidates/comments": { comments: [] },
      "/assistant/ask": { reply: "Todavía no la comparás.", citations: [], proposal },
      "/suppliers": { suppliers: ["A", "B"] },
      "/activity": { imports: [], suppliers: [] },
      "/memories": [],
    };
    return path in answers ? reply(answers[path]) : reply({ error: { code: "not_found", message: "gone" } }, 404);
  });
  return { api: createApiClient(fetchImpl), writes };
}

const click = async (name: string, scope: HTMLElement = document.body) =>
  userEvent.click(await within(scope).findByRole("button", { name }));

async function ask(text: string) {
  await userEvent.type(await screen.findByLabelText("Ask the Pricor assistant"), text);
  await userEvent.keyboard("{Enter}");
}

async function confirmPair() {
  const chat = screen.getByRole("complementary", { name: "Pricor assistant" });
  await click("Compare this one", chat);
  await click("It is the same", chat);
  await click("Confirm", chat);
  await within(chat).findByText('"Cinta" is now compared.');
  return chat;
}

it("saves a pair from the chat only with its key, and goes to it", async () => {
  const { api, writes } = makeServer();
  renderWithI18n(<AppShell api={api} />);
  await click("Assistant");
  await ask("who has the cheapest tape?");
  await screen.findByRole("button", { name: "Compare this one" });
  await ask("yes, save it");
  await waitFor(() => expect(screen.getAllByRole("button", { name: "Compare this one" })).toHaveLength(2));
  expect(writes).not.toContain("POST /compared-products");

  await click("New chat");
  await ask("who has the cheapest tape?");
  const chat = await confirmPair();
  expect(writes.filter((write) => write === "POST /compared-products")).toHaveLength(1);

  await click("Close assistant", chat); // the answer remembers that it was saved
  await click("Assistant");
  await click("See the comparison");
  await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Cinta" })).toHaveFocus());
});

it("shows the new pair in the table behind the chat, with no key to go there", async () => {
  const { api } = makeServer();
  renderWithI18n(<AppShell api={api} />);
  await click("Compare suppliers", await screen.findByRole("navigation"));
  await screen.findByText("Add a product");
  await click("Assistant");
  await ask("who has the cheapest tape?");
  await screen.findByRole("button", { name: "Compare this one" });
  await confirmPair();
  expect(await screen.findByRole("heading", { level: 2, name: "Cinta" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "See the comparison" })).not.toBeInTheDocument();
});
