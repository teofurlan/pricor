import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient } from "./client";
import type { ImportProgressStage, SessionState } from "./types";
import { session } from "../../test/fixtures";

function streamResponse(chunks: string[], contentType = "application/x-ndjson"): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": contentType } });
}

describe("createImportWithProgress", () => {
  it("streams NDJSON stages across chunk boundaries and resolves the session", async () => {
    const expected = session({ id: "s-stream", status: "questions_pending" });
    const ndjson = [
      `${JSON.stringify({ type: "stage", stage: "reading" })}\n`,
      `${JSON.stringify({ type: "stage", stage: "profiling" })}\n${JSON.stringify({ type: "stage", stage: "classifying" }).slice(0, 14)}`,
      `${JSON.stringify({ type: "stage", stage: "classifying" }).slice(14)}\n`,
      `${JSON.stringify({ type: "stage", stage: "building_plan" })}\n${JSON.stringify({ type: "result", session: expected })}\n`,
    ];
    const fetchMock = vi.fn().mockResolvedValue(streamResponse(ndjson));
    const api = createApiClient(fetchMock);
    const seen: ImportProgressStage[] = [];

    const result = await api.createImportWithProgress!(
      { file: new File(["a,b"], "lista.csv"), supplierName: "Acme", language: "es" },
      (stage) => seen.push(stage),
    );

    expect(seen).toEqual(["reading", "profiling", "classifying", "building_plan"]);
    expect(result).toEqual(expected);
    const [, init] = fetchMock.mock.calls[0];
    expect((init?.headers as Record<string, string>)?.Accept).toBe("application/x-ndjson");
  });

  it("throws ApiError with details when the stream emits an error event", async () => {
    const ndjson = [
      `${JSON.stringify({ type: "stage", stage: "reading" })}\n`,
      `${JSON.stringify({
        type: "error",
        status: 422,
        error: {
          code: "not_a_price_list",
          message: "does not look like a price list",
          details: { verdict: "not_price_list", reasons: ["no_prices"] },
        },
      })}\n`,
    ];
    const api = createApiClient(vi.fn().mockResolvedValue(streamResponse(ndjson)));

    await expect(
      api.createImportWithProgress!(
        { file: new File(["x"], "notas.csv"), supplierName: "Acme", language: "es" },
        () => undefined,
      ),
    ).rejects.toMatchObject({
      status: 422,
      code: "not_a_price_list",
      details: { verdict: "not_price_list", reasons: ["no_prices"] },
    } satisfies Partial<ApiError>);
  });

  it("falls back cleanly to plain JSON when the server ignores NDJSON", async () => {
    const expected: SessionState = session({ id: "s-json" });
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(expected), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const api = createApiClient(fetchMock);
    const seen: ImportProgressStage[] = [];

    const result = await api.createImportWithProgress!(
      { file: new File(["a,b"], "lista.csv"), supplierName: "Acme", language: "en" },
      (stage) => seen.push(stage),
    );

    expect(seen).toEqual([]);
    expect(result).toEqual(expected);
  });
});
