import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "./client";
import { WARM_UP_ROUNDS } from "./warmUp";

describe("warmUp in the api client", () => {
  it("POSTs to /warm-up", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ models: "ready" }), { status: 200 }));

    await createApiClient(fetchMock).warmUp();

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/warm-up");
    expect(init.method).toBe("POST");
  });

  it("swallows a network failure", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("offline"));

    await expect(createApiClient(fetchMock).warmUp()).resolves.toBeUndefined();
  });

  it("swallows an error response", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("boom", { status: 500 }));

    await expect(createApiClient(fetchMock).warmUp()).resolves.toBeUndefined();
  });
});

describe("warmUp while the server is still loading", () => {
  const reply = (models: string) => new Response(JSON.stringify({ models }), { status: 200 });

  it("asks again while the models are loading and stops once they are ready", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(reply("loading"))
      .mockResolvedValueOnce(reply("loading"))
      .mockResolvedValueOnce(reply("ready"));

    await createApiClient(fetchMock).warmUp();

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls.every(([url]) => url === "/warm-up")).toBe(true);
  });

  it("stops when the models are unavailable", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply("loading")).mockResolvedValueOnce(reply("unavailable"));

    await createApiClient(fetchMock).warmUp();

    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("stops at the first failure", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(reply("loading"))
      .mockResolvedValueOnce(new Response("boom", { status: 503 }))
      .mockResolvedValue(reply("loading"));

    await createApiClient(fetchMock).warmUp();

    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("stops when the answer is not the expected JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("", { status: 200 }));

    await createApiClient(fetchMock).warmUp();

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("gives up after a fixed number of rounds", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => reply("loading"));

    await createApiClient(fetchMock).warmUp();

    expect(fetchMock).toHaveBeenCalledTimes(WARM_UP_ROUNDS);
  });
});
