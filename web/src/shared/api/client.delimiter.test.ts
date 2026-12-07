import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "./client";

describe("CSV delimiter in the api client", () => {
  const api = createApiClient(vi.fn());

  it("leaves every URL unchanged when no delimiter or the comma is given", () => {
    expect(api.exportUrl("s1", "csv")).toBe("/imports/s1/export?format=csv");
    expect(api.exportUrl("s1", "csv", "comma")).toBe("/imports/s1/export?format=csv");
    expect(api.rejectedUrl("s1", "csv", "comma")).toBe("/imports/s1/rejected?format=csv");
    expect(api.reportUrl("s1", "0.25", "csv", "comma")).toBe("/imports/s1/report/export?format=csv&threshold=0.25");
  });

  it("adds the semicolon only to CSV URLs", () => {
    expect(api.exportUrl("s1", "csv", "semicolon")).toBe("/imports/s1/export?format=csv&delimiter=semicolon");
    expect(api.rejectedUrl("s1", "csv", "semicolon")).toBe("/imports/s1/rejected?format=csv&delimiter=semicolon");
    expect(api.reportUrl("s1", undefined, "csv", "semicolon")).toBe("/imports/s1/report/export?format=csv&delimiter=semicolon");
    expect(api.reportUrl("s1", "0.25", "csv", "semicolon")).toBe("/imports/s1/report/export?format=csv&threshold=0.25&delimiter=semicolon");
  });

  it("never adds it to XLSX URLs", () => {
    expect(api.exportUrl("s1", "xlsx", "semicolon")).toBe("/imports/s1/export?format=xlsx");
    expect(api.rejectedUrl("s1", "xlsx", "semicolon")).toBe("/imports/s1/rejected?format=xlsx");
    expect(api.reportUrl("s1", "0.25", "xlsx", "semicolon")).toBe("/imports/s1/report/export?format=xlsx&threshold=0.25");
  });

  it("sends the delimiter of a combined CSV only when it is the semicolon", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response("a;b", { status: 200 })));
    const client = createApiClient(fetchMock);

    await client.downloadCombined(["s1"], "csv", "products", "semicolon");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ session_ids: ["s1"], format: "csv", kind: "products", delimiter: "semicolon" });

    await client.downloadCombined(["s1"], "csv", "products");
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ session_ids: ["s1"], format: "csv", kind: "products" });

    await client.downloadCombined(["s1"], "xlsx", "rejected", "semicolon");
    expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({ session_ids: ["s1"], format: "xlsx", kind: "rejected" });
  });

  it("keeps the internal preview read on the comma", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response("a,b\n1,2", { status: 200 })));
    await createApiClient(fetchMock).exportSheet("s1", "products");
    expect(fetchMock.mock.calls[0][0]).toBe("/imports/s1/export?format=csv");
  });
});
