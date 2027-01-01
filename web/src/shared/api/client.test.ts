import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  it("uploads the file as multipart form data", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "s1" }, 201));
    const api = createApiClient(fetchMock);
    const file = new File(["a,b"], "lista.csv", { type: "text/csv" });

    await api.createImport({ file, supplierName: "Acme", sheet: "Hoja1", language: "es" });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/imports");
    expect(init.method).toBe("POST");
    const form = init.body as FormData;
    expect(form.get("supplier_name")).toBe("Acme");
    expect(form.get("sheet")).toBe("Hoja1");
    expect(form.get("language")).toBe("es");
    expect((form.get("file") as File).name).toBe("lista.csv");
  });

  it("leaves the sheet out when it is blank", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "s1" }, 201));
    const api = createApiClient(fetchMock);
    const file = new File(["a"], "a.csv");
    await api.createImport({ file, supplierName: "Acme", sheet: "  ", language: "en" });
    expect((fetchMock.mock.calls[0][1].body as FormData).has("sheet")).toBe(false);
  });

  it("sends the note trimmed, and leaves it out when blank", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => jsonResponse({ id: "s1" }, 201));
    const api = createApiClient(fetchMock);
    const file = new File(["a"], "a.csv");

    await api.createImport({ file, supplierName: "Acme", language: "es", note: "  precios con IVA  " });
    await api.createImport({ file, supplierName: "Acme", language: "es", note: "   " });
    await api.createImport({ file, supplierName: "Acme", language: "es" });

    const forms = fetchMock.mock.calls.map(([, init]) => init.body as FormData);
    expect(forms[0].get("note")).toBe("precios con IVA");
    expect(forms[1].has("note")).toBe(false);
    expect(forms[2].has("note")).toBe(false);
  });

  it("asks for a fresh import only when told to", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => jsonResponse({ id: "s1" }, 201));
    const api = createApiClient(fetchMock);
    const file = new File(["a"], "a.csv");

    await api.createImport({ file, supplierName: "Acme", language: "en" });
    await api.createImport({ file, supplierName: "Acme", language: "en", forceFirstImport: true });

    const forms = fetchMock.mock.calls.map(([, init]) => init.body as FormData);
    expect(forms[0].has("force_first_import")).toBe(false);
    expect(forms[1].get("force_first_import")).toBe("true");
  });

  it("sends header, roles and answers as JSON", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => jsonResponse({ id: "s1" }));
    const api = createApiClient(fetchMock);

    await api.chooseHeader("s1", null);
    await api.setRoles("s1", { 2: "cost_price" });
    await api.answer("s1", "currency", "ARS");
    await api.answer("s1", "currency", "ARS", true);

    const calls = fetchMock.mock.calls.map(([url, init]) => [url, init.method, init.body]);
    expect(calls).toEqual([
      ["/imports/s1/header", "PUT", JSON.stringify({ row_index: null })],
      ["/imports/s1/roles", "PUT", JSON.stringify({ roles: { 2: "cost_price" } })],
      ["/imports/s1/answers", "POST", JSON.stringify({ question_id: "currency", option: "ARS" })],
      ["/imports/s1/answers", "POST", JSON.stringify({ question_id: "currency", option: "ARS", confirmed: true })],
    ]);
  });

  it("lists sheets for an uploaded workbook file", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ sheets: ["Hoja 1", "Hoja 2"] }));
    const api = createApiClient(fetchMock);
    const file = new File(["dummy"], "catalogo.xlsx");

    const sheets = await api.listSheets(file);

    expect(sheets).toEqual(["Hoja 1", "Hoja 2"]);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/sheets");
    expect(init.method).toBe("POST");
    const form = init.body as FormData;
    expect((form.get("file") as File).name).toBe("catalogo.xlsx");
  });

  it("requests a preview page with offset and limit", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ items: [] }));
    await createApiClient(fetchMock).preview("s1", 50, 25);
    expect(fetchMock.mock.calls[0][0]).toBe("/imports/s1/preview?offset=50&limit=25");
  });

  it("includes q and status query params when preview filters are active", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(jsonResponse({ items: [] })));
    const client = createApiClient(fetchMock);
    await client.preview("s1", 0, 50, { query: "  lámpara  ", status: "rejected" });
    expect(fetchMock.mock.calls[0][0]).toBe("/imports/s1/preview?offset=0&limit=50&q=l%C3%A1mpara&status=rejected");

    await client.preview("s1", 0, 50, { query: "   ", status: "all" });
    expect(fetchMock.mock.calls[1][0]).toBe("/imports/s1/preview?offset=0&limit=50");

    await client.preview("s1", 0, 50, { query: "", status: "rejected" }, 53);
    expect(fetchMock.mock.calls[2][0]).toBe("/imports/s1/preview?offset=0&limit=50&status=rejected&row_number=53");
  });

  it("builds download links for both formats", () => {
    const api = createApiClient(vi.fn());
    expect(api.exportUrl("s 1", "xlsx")).toBe("/imports/s%201/export?format=xlsx");
    expect(api.rejectedUrl("s1", "csv")).toBe("/imports/s1/rejected?format=csv");
  });

  it("sends continue_anyway only when asked", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => jsonResponse({ id: "s1" }, 201));
    const api = createApiClient(fetchMock);
    const file = new File(["a"], "a.csv");
    await api.createImport({ file, supplierName: "Acme", language: "en" });
    await api.createImport({ file, supplierName: "Acme", language: "en", continueAnyway: true });
    expect((fetchMock.mock.calls[0][1].body as FormData).has("continue_anyway")).toBe(false);
    expect((fetchMock.mock.calls[1][1].body as FormData).get("continue_anyway")).toBe("true");
  });

  it("keeps the details of a not_a_price_list error and leaves them out of other errors", async () => {
    const envelope = { error: { code: "not_a_price_list", message: "the file does not look like a price list", details: { verdict: "unsure", reasons: ["no_prices", "few_rows"] } } };
    const api = createApiClient(vi.fn().mockResolvedValue(jsonResponse(envelope, 422)));
    const failure = await api.createImport({ file: new File(["a"], "a.csv"), supplierName: "Acme", language: "en" }).catch((error) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure.code).toBe("not_a_price_list");
    expect(failure.details).toEqual({ verdict: "unsure", reasons: ["no_prices", "few_rows"] });

    const plain = createApiClient(vi.fn().mockResolvedValue(jsonResponse({ error: { code: "unreadable_file", message: "x" } }, 422)));
    const other = await plain.createImport({ file: new File(["a"], "a.csv"), supplierName: "Acme", language: "en" }).catch((error) => error);
    expect(other.details).toBeUndefined();
  });

  it("turns the error envelope into an ApiError", async () => {
    const body = { error: { code: "no_accepted_rows", message: "nothing to approve" } };
    const api = createApiClient(vi.fn().mockResolvedValue(jsonResponse(body, 409)));

    const failure = await api.approve("s1").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 409, code: "no_accepted_rows", message: "nothing to approve" });
  });

  it("reports a non-JSON failure as an unexpected error with its status", async () => {
    const html = new Response("<html>bad gateway</html>", { status: 502 });
    const failure = await createApiClient(vi.fn().mockResolvedValue(html))
      .getImport("s1")
      .catch((error: unknown) => error);
    expect(failure).toMatchObject({ status: 502, code: "unexpected_response" });
  });

  it("reports an unreachable server as a network error", async () => {
    const api = createApiClient(vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const failure = await api.getImport("s1").catch((error: unknown) => error);
    expect(failure).toMatchObject({ status: 0, code: "network_error" });
  });

  it("fetches server config from GET /config", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ model_provider: "gemini", demo: false }));
    const api = createApiClient(fetchMock);
    const cfg = await api.config();
    expect(cfg).toEqual({ model_provider: "gemini", demo: false });
    expect(fetchMock).toHaveBeenCalledWith("/config", undefined);
  });

  it("signs in with Google via POST /workspace/google and unlinks via DELETE /workspace/google", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ status: "linked", link: "https://pricor.test/#w=abc", account: { email: "ana@example.com" } }))
      .mockResolvedValueOnce(jsonResponse({ status: "switched", link: "https://pricor.test/#w=xyz", account: { email: "ana@example.com" } }))
      .mockResolvedValueOnce(jsonResponse({ link: "https://pricor.test/#w=xyz", account: null }));
    const api = createApiClient(fetchMock);

    const linked = await api.googleSignIn!("id-token-1");
    expect(linked).toEqual({ status: "linked", link: "https://pricor.test/#w=abc", account: { email: "ana@example.com" } });

    const switched = await api.googleSignIn!("id-token-2", "use_account");
    expect(switched).toEqual({ status: "switched", link: "https://pricor.test/#w=xyz", account: { email: "ana@example.com" } });

    const unlinked = await api.unlinkGoogleAccount!();
    expect(unlinked).toEqual({ link: "https://pricor.test/#w=xyz", account: null });

    expect(fetchMock.mock.calls).toEqual([
      ["/workspace/google", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ credential: "id-token-1", resolution: "auto" }) }],
      ["/workspace/google", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ credential: "id-token-2", resolution: "use_account" }) }],
      ["/workspace/google", { method: "DELETE" }],
    ]);
  });

  it("lists saved suppliers from GET /suppliers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ suppliers: ["Distribuidora Norte", "Ferretería Sur"] }));
    const api = createApiClient(fetchMock);

    const suppliers = await api.listSuppliers();

    expect(suppliers).toEqual(["Distribuidora Norte", "Ferretería Sur"]);
    expect(fetchMock).toHaveBeenCalledWith("/suppliers", undefined);
  });

  it("calls email/password auth and reset endpoints with JSON bodies", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ status: "linked", link: "https://pricor.test/app#w=a", account: { email: "ada@example.com" } }, 201))
      .mockResolvedValueOnce(jsonResponse({ status: "switched", link: "https://pricor.test/app#w=a", account: { email: "ada@example.com" } }))
      .mockResolvedValueOnce(jsonResponse({ status: "signed_out" }))
      .mockResolvedValueOnce(jsonResponse({ status: "sent" }))
      .mockResolvedValueOnce(jsonResponse({ status: "reset" }))
      .mockResolvedValueOnce(jsonResponse({ status: "switched", link: "https://pricor.test/app#w=a", account: { email: "ada@example.com" } }));
    const api = createApiClient(fetchMock);

    await api.signUp!("ada@example.com", "secret-123", "2026-12-30");
    await api.signIn!("ada@example.com", "secret-123", "use_account");
    await api.signOut!();
    await api.requestPasswordReset!("ada@example.com");
    await api.confirmPasswordReset!("tok-reset", "new-secret-123");
    await api.googleSignIn!("cred-1", "auto", "secret-123", "2026-12-30");

    expect(fetchMock.mock.calls).toEqual([
      ["/workspace/sign-up", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: "ada@example.com", password: "secret-123", terms_version: "2026-12-30" }) }],
      ["/workspace/sign-in", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: "ada@example.com", password: "secret-123", resolution: "use_account" }) }],
      ["/workspace/sign-out", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) }],
      ["/workspace/password-reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: "ada@example.com" }) }],
      ["/workspace/password-reset/confirm", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: "tok-reset", password: "new-secret-123" }) }],
      ["/workspace/google", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ credential: "cred-1", resolution: "auto", password: "secret-123", terms_version: "2026-12-30" }) }],
    ]);
  });

  it("deletes the workspace the page showed, with a proof only when there is one", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => jsonResponse({ status: "deleted" }));
    const api = createApiClient(fetchMock);

    await api.deleteWorkspace!("tok-1");
    await api.deleteWorkspace!("tok-1", { password: "secret-123" });

    expect(fetchMock.mock.calls.map(([path, init]) => [path, init.method, JSON.parse(init.body)])).toEqual([
      ["/workspace/delete", "POST", { token: "tok-1" }],
      ["/workspace/delete", "POST", { token: "tok-1", password: "secret-123" }],
    ]);
  });

  it("posts screen context and history to POST /assistant/ask", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ reply: "Ok", citations: [] }));
    const api = createApiClient(fetchMock);

    const reply = await api.askAssistant({
      message: "¿Qué paso sigue?",
      screen: "questions",
      language: "es",
      session_id: "s1",
      supplier_name: "Acme",
      history: [{ role: "user", text: "Hola" }],
    });

    expect(reply).toEqual({ reply: "Ok", citations: [] });
    expect(fetchMock).toHaveBeenCalledWith("/assistant/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: "¿Qué paso sigue?",
        screen: "questions",
        language: "es",
        session_id: "s1",
        supplier_name: "Acme",
        history: [{ role: "user", text: "Hola" }],
      }),
    });
  });
});
