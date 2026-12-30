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
});
