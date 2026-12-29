import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type SampleApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import type { SampleListing } from "../shared/api/types";
import type { Handoff } from "../shared/lib/handoff";
import { previewPage, session } from "../test/fixtures";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const taken = vi.hoisted(() => ({
  queue: [] as (Handoff | null)[],
  saved: [] as Handoff[],
  calls: 0,
  takeImpl: null as (() => Promise<Handoff | null>) | null,
}));
vi.mock("../shared/lib/handoff", async (original) => ({
  ...(await original<typeof import("../shared/lib/handoff")>()),
  takeHandoff: vi.fn(async () => {
    taken.calls += 1;
    if (taken.takeImpl) return taken.takeImpl();
    return taken.queue.shift() ?? null;
  }),
  saveHandoff: vi.fn(async (handoff: Handoff) => {
    taken.saved.push(handoff);
  }),
}));

const listing: SampleListing = {
  id: "demo-1",
  file_name: "demo-semana-1.xlsx",
  supplier_name: "Distribuidora Ejemplo",
  week: 1,
  title: { en: "Example distributor, week 1", es: "Distribuidora Ejemplo, semana 1" },
  description: { en: "About 300 products.", es: "Unos 300 productos." },
};

function api(overrides: Partial<ApiClient & SampleApiClient> = {}): ApiClient & SampleApiClient {
  return {
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    preview: vi.fn().mockResolvedValue(previewPage()),
    createImport: vi.fn().mockResolvedValue(session({ status: "questions_pending" })),
    activity: vi.fn().mockResolvedValue({ imports: [] }),
    config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true }),
    listSamples: vi.fn().mockResolvedValue([listing]),
    downloadSample: vi.fn().mockResolvedValue(new File(["x"], "demo-semana-1.xlsx")),
    ...overrides,
  } as unknown as ApiClient & SampleApiClient;
}

function render(client: ApiClient & SampleApiClient, { handoff = true }: { handoff?: boolean } = {}) {
  window.history.replaceState(null, "", handoff ? "/app?handoff" : "/app");
  return renderWithI18n(<ServerConfigProvider api={client}><AppShell api={client} /></ServerConfigProvider>);
}

beforeEach(() => {
  taken.queue = [];
  taken.saved = [];
  taken.calls = 0;
  taken.takeImpl = null;
});

afterEach(() => {
  window.history.replaceState(null, "", "/app");
});

describe("ImportWizard hand-off", () => {
  it("starts the import of a handed-off file with supplier, note and language", async () => {
    const file = new File(["a,b"], "lista.csv");
    taken.queue = [{ file, supplierName: "Acme", note: "Precios en dólares", createdAt: Date.now() }];
    const client = api();
    render(client);

    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    expect(client.createImport).toHaveBeenCalledWith({ file, supplierName: "Acme", note: "Precios en dólares", language: "en" });
    // The import view, not Home: the opened session shows in the rail.
    expect(await screen.findByText("Ferreteria Ejemplo")).toBeInTheDocument();
  });

  it("shows the in-progress state while the import is being created", async () => {
    taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
    const client = api({ createImport: vi.fn(() => new Promise(() => undefined)) as ApiClient["createImport"] });
    render(client);

    expect(await screen.findByText(/Working|Reading|Getting/i)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Home/i })).toBeNull();
  });

  it("downloads a handed-off sample before starting the import, without a blank note", async () => {
    taken.queue = [{ sampleId: "demo-1", supplierName: "Distribuidora Ejemplo", note: "", createdAt: Date.now() }];
    const client = api();
    render(client);

    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    expect(client.downloadSample).toHaveBeenCalledWith(listing);
    const input = (client.createImport as ReturnType<typeof vi.fn>).mock.calls[0][0];
    expect(input.file.name).toBe("demo-semana-1.xlsx");
    expect(input.supplierName).toBe("Distribuidora Ejemplo");
    expect(input).not.toHaveProperty("note");
  });

  it("shows the error and starts nothing when the sample cannot be fetched", async () => {
    taken.queue = [{ sampleId: "nope", supplierName: "Acme", createdAt: Date.now() }];
    const client = api();
    render(client);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(client.createImport).not.toHaveBeenCalled();
  });

  describe("reading state in the dropzone", () => {
    const pending = <T,>() => {
      let resolve!: (value: T) => void;
      let reject!: (reason: unknown) => void;
      const promise = new Promise<T>((ok, no) => { resolve = ok; reject = no; });
      return { promise, resolve, reject };
    };

    it("shows the handed-off file being read instead of the idle prompt, then clears it", async () => {
      taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
      const creating = pending<ReturnType<typeof session>>();
      const client = api({ createImport: vi.fn(() => creating.promise) as unknown as ApiClient["createImport"] });
      render(client);

      expect(await screen.findByText("lista.csv")).toBeInTheDocument();
      expect(screen.getByText("Acme")).toBeInTheDocument();
      expect(screen.getAllByText("Reading the file…").length).toBeGreaterThan(0);
      expect(document.querySelector(".dropzone__prompt")).toBeNull();
      expect(document.querySelector(".dropzone")).toHaveAttribute("aria-busy", "true");
      // One announcement only: the bottom working line stays out while the dropzone shows it.
      expect(document.querySelector(".working")).toBeNull();

      creating.resolve(session({ status: "questions_pending" }));
      await screen.findByText("Ferreteria Ejemplo");
      await waitFor(() => expect(document.querySelector(".dropzone--reading")).toBeNull());
    });

    it("covers the sample download too, under the sample's title", async () => {
      taken.queue = [{ sampleId: "demo-1", supplierName: "Distribuidora Ejemplo", createdAt: Date.now() }];
      const download = pending<File>();
      const client = api({ downloadSample: vi.fn(() => download.promise) as unknown as SampleApiClient["downloadSample"] });
      render(client);

      await waitFor(() => {
        const reading = document.querySelector<HTMLElement>(".dropzone--reading");
        expect(reading).not.toBeNull();
        expect(within(reading!).getByText("Example distributor, week 1")).toBeInTheDocument();
      });
      expect(client.createImport).not.toHaveBeenCalled();

      download.resolve(new File(["x"], "demo-semana-1.xlsx"));
      await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    });

    it("clears the reading state when the import fails", async () => {
      taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
      const client = api({ createImport: vi.fn().mockRejectedValue(new ApiError(500, "internal_error", "boom")) as unknown as ApiClient["createImport"] });
      render(client);

      expect(await screen.findByRole("alert")).toBeInTheDocument();
      await waitFor(() => expect(document.querySelector(".dropzone--reading")).toBeNull());
      expect(document.querySelector(".dropzone__prompt")).not.toBeNull();
    });

    it("clears the reading state for an unknown sample", async () => {
      taken.queue = [{ sampleId: "nope", supplierName: "Acme", createdAt: Date.now() }];
      render(api());

      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(document.querySelector(".dropzone--reading")).toBeNull();
    });
  });

  it("leaves Home as it was and does not consume a pending hand-off without ?handoff", async () => {
    taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
    const client = api();
    render(client, { handoff: false });

    await waitFor(() => expect(client.activity).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(taken.calls).toBe(0);
    expect(client.createImport).not.toHaveBeenCalled();
  });

  it("keeps file, supplier and note when createImport fails and retries without re-reading IndexedDB", async () => {
    const file = new File(["a,b"], "lista.csv");
    taken.queue = [{ file, supplierName: "Acme", note: "Precios con IVA", createdAt: Date.now() }];
    const createImport = vi.fn()
      .mockRejectedValueOnce(new ApiError(500, "internal_error", "boom"))
      .mockResolvedValueOnce(session({ status: "questions_pending" }));
    const client = api({ createImport: createImport as unknown as ApiClient["createImport"] });
    render(client);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    const retry = await screen.findByRole("button", { name: "Try again with the same list" });
    await userEvent.click(retry);

    await waitFor(() => expect(createImport).toHaveBeenCalledTimes(2));
    expect(createImport).toHaveBeenLastCalledWith({
      file,
      supplierName: "Acme",
      note: "Precios con IVA",
      language: "en",
    });
    // IndexedDB was only read once on initial mount, never again on retry
    expect(taken.calls).toBe(1);
    expect(await screen.findByText("Ferreteria Ejemplo")).toBeInTheDocument();
  });

  it("does not start a second import if the user already submitted a file while takeHandoff was pending, and restores the hand-off", async () => {
    let resolveTake!: (value: Handoff | null) => void;
    taken.takeImpl = () => new Promise<Handoff | null>((resolve) => { resolveTake = resolve; });

    let resolveManual!: (value: ReturnType<typeof session>) => void;
    const createImport = vi.fn(() => new Promise<ReturnType<typeof session>>((resolve) => { resolveManual = resolve; }));
    const client = api({ createImport: createImport as unknown as ApiClient["createImport"] });
    render(client, { handoff: true });

    // User chooses and submits a manual file before takeHandoff finishes
    const input = await waitFor(() => {
      const el = document.querySelector<HTMLInputElement>('input[type="file"]');
      expect(el).not.toBeNull();
      return el!;
    });
    const manualFile = new File(["manual"], "manual.csv", { type: "text/csv" });
    await userEvent.upload(input, manualFile);
    await waitFor(() => expect(screen.getByRole("button", { name: "Start import" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));

    await waitFor(() => expect(createImport).toHaveBeenCalledTimes(1));

    // Late hand-off resolves while manual import is still in flight -> must NOT overwrite or start a second import
    const lateHandoff: Handoff = { file: new File(["late"], "landing.csv"), supplierName: "Landing", note: "Nota", createdAt: Date.now() };
    resolveTake(lateHandoff);
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(createImport).toHaveBeenCalledTimes(1);
    expect(taken.saved).toEqual([lateHandoff]);
    expect(window.location.search).toContain("handoff");

    resolveManual(session({ status: "questions_pending" }));
    expect(await screen.findByText("Ferreteria Ejemplo")).toBeInTheDocument();
  });

  it("defers and resumes a hand-off when Google sign-in is in flight", async () => {
    let resolveTake!: (value: Handoff | null) => void;
    taken.takeImpl = () => new Promise<Handoff | null>((resolve) => { resolveTake = resolve; });

    let resolveGoogle!: (value: { status: "linked"; link: string; account: { email: string } }) => void;
    const googleSignIn = vi.fn(
      () => new Promise<{ status: "linked"; link: string; account: { email: string } }>((resolve) => { resolveGoogle = resolve; }),
    );
    const file = new File(["a,b"], "deferred.csv");
    const client = api({
      config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true, workspaces: true, google_client_id: "cid" }),
      workspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/app#w=tok" }),
      googleSignIn,
    } as Partial<ApiClient & SampleApiClient>);
    (window as Window & { __pricorGooglePrompt?: (cb: (cred: string) => void) => void }).__pricorGooglePrompt = (cb) => cb("cred-1");
    try {
      render(client, { handoff: true });

      // Start Google sign-in while takeHandoff is still reading IndexedDB
      const googleButton = await screen.findByRole("button", { name: /Continue with Google/i });
      await userEvent.click(googleButton);
      await waitFor(() => expect(googleSignIn).toHaveBeenCalledTimes(1));

      // Hand-off arrives while busyCount > 0 -> must wait instead of dropping or running concurrently
      resolveTake({ file, supplierName: "Acme", note: "Sin IVA", createdAt: Date.now() });
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(client.createImport).not.toHaveBeenCalled();

      // Once Google sign-in finishes, the deferred hand-off starts automatically with its note
      resolveGoogle({ status: "linked", link: "https://pricor.test/app#w=tok", account: { email: "ada@example.com" } });
      await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
      expect(client.createImport).toHaveBeenCalledWith({
        file,
        supplierName: "Acme",
        note: "Sin IVA",
        language: "en",
      });
    } finally {
      delete (window as Window & { __pricorGooglePrompt?: (cb: (cred: string) => void) => void }).__pricorGooglePrompt;
    }
  });

  it("asks for the workspace again when the first request failed, before sending the handed-off file", async () => {
    taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
    const order: string[] = [];
    const workspace = vi.fn()
      .mockImplementationOnce(() => { order.push("workspace failed"); return Promise.reject(new ApiError(0, "network_error", "unreachable")); })
      .mockImplementation(() => { order.push("workspace"); return Promise.resolve({ link: "https://pricor.test/app#w=tok" }); });
    const client = api({
      config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true, workspaces: true }),
      workspace,
      createImport: vi.fn(() => { order.push("import"); return Promise.resolve(session({ status: "questions_pending" })); }),
    } as Partial<ApiClient & SampleApiClient>);
    render(client);

    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    expect(order).toEqual(["workspace failed", "workspace", "import"]);
  });

  it("asks for the hand-off once per mount, so a re-render never replays it", async () => {
    taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
    const client = api();
    const { rerender } = render(client);
    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));

    rerender(<ServerConfigProvider api={client}><AppShell api={client} /></ServerConfigProvider>);
    taken.queue = [{ file: new File(["b"], "otra.csv"), supplierName: "Otro", createdAt: Date.now() }];
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(taken.calls).toBe(1);
    expect(client.createImport).toHaveBeenCalledTimes(1);
  });
});

describe("ImportWizard hand-off with a non-price-list file", () => {
  it("keeps the retry action when continuing anyway fails", async () => {
    const file = new File(["a,b"], "lista.csv");
    taken.queue = [{ file, supplierName: "Acme", createdAt: Date.now() }];
    const createImport = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(422, "not_a_price_list", "not a price list", { verdict: "not_price_list", reasons: ["no_prices"] }))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(api({ createImport: createImport as ApiClient["createImport"] }));

    await userEvent.click(await screen.findByRole("button", { name: "It is a price list, continue anyway" }));
    await waitFor(() => expect(createImport).toHaveBeenCalledTimes(2));
    expect(createImport.mock.calls[1][0]).toMatchObject({ file, continueAnyway: true });

    expect(await screen.findByRole("button", { name: "Try again with the same list" })).toBeInTheDocument();
  });
});

describe("ImportWizard hand-off retry after another upload", () => {
  it("drops the hand-off retry when the user uploads a different file", async () => {
    taken.queue = [{ file: new File(["a,b"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
    const createImport = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(422, "not_a_price_list", "not a price list", { verdict: "not_price_list", reasons: ["no_prices"] }))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(api({ createImport: createImport as ApiClient["createImport"] }));

    expect(await screen.findByRole("button", { name: "Try again with the same list" })).toBeInTheDocument();

    await userEvent.upload(screen.getByLabelText(/price list file/i), new File(["c,d"], "otra.csv"));
    await userEvent.click(screen.getByRole("button", { name: /^Start/ }));
    await waitFor(() => expect(createImport).toHaveBeenCalledTimes(2));

    await waitFor(() => expect(screen.queryByRole("button", { name: "Try again with the same list" })).toBeNull());
  });
});
