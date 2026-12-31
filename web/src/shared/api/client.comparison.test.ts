import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "./client";

function setup(status = 200) {
  const fetchImpl = vi.fn(async () => new Response(status === 204 ? null : "{}", { status }));
  return { api: createApiClient(fetchImpl), fetchImpl };
}

describe("compared products", () => {
  it.each([
    [undefined, "/compared-products"],
    [{ rate_type: "blue", side: "venta" } as const, "/compared-products?rate_type=blue&side=venta"],
    [{ rate: "1420,50" }, "/compared-products?rate=1420%2C50"],
  ])("asks for the table with the rate %o", async (choice, url) => {
    const { api, fetchImpl } = setup();
    await api.compareProducts(choice);
    expect(fetchImpl).toHaveBeenCalledWith(url, undefined);
  });

  it("sends the supplier to remove as a query, since names can have slashes", async () => {
    const { api, fetchImpl } = setup();
    await api.removePresentation("p1", "A/B & C");
    expect(fetchImpl).toHaveBeenCalledWith("/compared-products/p1/presentation?supplier=A%2FB%20%26%20C", { method: "DELETE" });
  });

  it("deletes a product without a body in the answer", async () => {
    const { api } = setup(204);
    await expect(api.deleteComparedProduct("p1")).resolves.toBeUndefined();
  });

  it.each([
    [["cinta 20 m"], "/compared-products/search?q=cinta+20+m"],
    [["cinta", "A/B & C"], "/compared-products/search?q=cinta&supplier=A%2FB+%26+C"],
  ])("searches the approved lists with %o", async ([text, supplier], url) => {
    const { api, fetchImpl } = setup();
    await api.searchProducts(text, supplier);
    expect(fetchImpl).toHaveBeenCalledWith(url, undefined);
  });

  it("asks for the candidates of one row", async () => {
    const { api, fetchImpl } = setup();
    await api.suggestCandidates("A", "10/20");
    expect(fetchImpl).toHaveBeenCalledWith("/compared-products/candidates?supplier=A&supplier_code=10%2F20", undefined);
  });

  it("asks for the comments of a model apart from the candidates", async () => {
    const { api, fetchImpl } = setup();
    await api.commentCandidates("A", "10/20");
    expect(fetchImpl).toHaveBeenCalledWith("/compared-products/candidates/comments", expect.objectContaining({
      method: "POST", body: JSON.stringify({ supplier: "A", supplier_code: "10/20" }),
    }));
  });

  it("creates a product with everything the user confirmed", async () => {
    const { api, fetchImpl } = setup(201);
    const presentations = [{
      supplier: "A", supplier_code: "A-1", description: "Cinta", quantity: "10", unit: "piece" as const, equivalent: false,
    }];
    await api.createComparedProduct("Cinta", presentations);
    expect(fetchImpl).toHaveBeenCalledWith("/compared-products", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Cinta", presentations }),
    });

    const seen = { supplier: "A", supplier_code: "A-1", version: "v1" };
    await api.createComparedProduct("Cinta", presentations, seen);
    expect(fetchImpl).toHaveBeenLastCalledWith("/compared-products", expect.objectContaining({
      body: JSON.stringify({ name: "Cinta", presentations, seen }),
    }));
  });
});
