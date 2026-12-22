import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "./client";

describe("unfinished imports endpoints", () => {
  it("lists up to 50 unfinished imports", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response(JSON.stringify({ imports: [{ id: "s1" }] }), { status: 200 }));
    await expect(createApiClient(fetchImpl).listUnfinishedImports!()).resolves.toEqual([{ id: "s1" }]);
    expect(fetchImpl).toHaveBeenCalledWith("/imports?limit=50", undefined);
  });

  it("discards one import", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    await expect(createApiClient(fetchImpl).discardImport!("a b")).resolves.toBeUndefined();
    expect(fetchImpl).toHaveBeenCalledWith("/imports/a%20b", { method: "DELETE" });
  });
});
