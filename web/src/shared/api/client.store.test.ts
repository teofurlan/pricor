import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "./client";

describe("matchStore", () => {
  it("sends the store's file of a signed import as a form", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response(JSON.stringify({ import_id: "a/b" }), { status: 200 }));
    const file = new File(["x"], "productos.csv");

    await expect(createApiClient(fetchImpl).matchStore("a/b", file)).resolves.toEqual({ import_id: "a/b" });

    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("/imports/a%2Fb/store-match");
    expect(init.method).toBe("POST");
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("reports a refused file with its code", async () => {
    const body = JSON.stringify({ error: { code: "not_a_store_export", message: "columns missing" } });
    const fetchImpl = vi.fn().mockResolvedValue(new Response(body, { status: 422 }));

    await expect(createApiClient(fetchImpl).matchStore("s1", new File(["x"], "a.csv"))).rejects.toMatchObject({ code: "not_a_store_export" });
  });
});

describe("linkStoreItems", () => {
  it("sends only what identifies each product", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    const variant = [{ property: "Talle", value: "S" }];
    const item = { url_id: "remera", variant, name: "Remera", sku: "R1" };
    await createApiClient(fetchImpl).linkStoreItems("a/b", "00123", [item]);

    const [url, init] = fetchImpl.mock.calls[0];
    expect([url, init.method]).toEqual(["/imports/a%2Fb/store-links", "PUT"]);
    expect(JSON.parse(init.body as string)).toEqual({ supplier_code: "00123", items: [{ url_id: "remera", variant }] });
  });
});

describe("updateStore", () => {
  const file = new File(["x"], "productos.csv");

  it("sends the store's file with the approved prices and returns the new one", async () => {
    const headers = { "Content-Disposition": 'attachment; filename="pricor-norte-s1-tiendanube.csv"' };
    const fetchImpl = vi.fn().mockResolvedValue(new Response("csv", { status: 200, headers }));
    const { blob, fileName } = await createApiClient(fetchImpl).updateStore("a/b", file, { 2: "1250.00" });

    const [url, init] = fetchImpl.mock.calls[0];
    expect([url, init.method]).toEqual(["/imports/a%2Fb/store-update", "POST"]);
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
    expect((init.body as FormData).get("prices")).toBe('{"2":"1250.00"}');
    expect([await blob.text(), fileName]).toEqual(["csv", "pricor-norte-s1-tiendanube.csv"]);
  });

  it("reports why it was refused", async () => {
    const body = JSON.stringify({ error: { code: "store_review_changed", message: "compare again" } });
    const fetchImpl = vi.fn().mockResolvedValue(new Response(body, { status: 409 }));

    await expect(createApiClient(fetchImpl).updateStore("s1", file, {})).rejects.toMatchObject({ code: "store_review_changed" });
  });
});
