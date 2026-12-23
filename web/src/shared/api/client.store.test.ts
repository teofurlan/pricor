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
