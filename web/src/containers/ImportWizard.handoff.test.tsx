import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type SampleApiClient } from "../api/client";
import { ServerConfigProvider } from "../api/serverConfig";
import type { SampleListing } from "../api/types";
import type { Handoff } from "../lib/handoff";
import { previewPage, session } from "../test/fixtures";
import { renderWithI18n } from "../test/render";
import { ImportWizard } from "./ImportWizard";

const taken = vi.hoisted(() => ({ queue: [] as (Handoff | null)[], calls: 0 }));
vi.mock("../lib/handoff", async (original) => ({
  ...(await original<typeof import("../lib/handoff")>()),
  takeHandoff: vi.fn(async () => {
    taken.calls += 1;
    return taken.queue.shift() ?? null;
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

function render(client: ApiClient & SampleApiClient) {
  return renderWithI18n(<ServerConfigProvider api={client}><ImportWizard api={client} /></ServerConfigProvider>);
}

beforeEach(() => {
  taken.queue = [];
  taken.calls = 0;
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

      expect(await screen.findByText("Example distributor, week 1")).toBeInTheDocument();
      expect(document.querySelector(".dropzone--reading")).not.toBeNull();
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

  it("leaves Home as it was when there is no hand-off", async () => {
    const client = api();
    render(client);

    await waitFor(() => expect(taken.calls).toBe(1));
    expect(client.createImport).not.toHaveBeenCalled();
    expect(client.activity).toHaveBeenCalled();
  });

  it("asks for the hand-off once per mount, so a re-render never replays it", async () => {
    taken.queue = [{ file: new File(["a"], "lista.csv"), supplierName: "Acme", createdAt: Date.now() }];
    const client = api();
    const { rerender } = render(client);
    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));

    rerender(<ServerConfigProvider api={client}><ImportWizard api={client} /></ServerConfigProvider>);
    taken.queue = [{ file: new File(["b"], "otra.csv"), supplierName: "Otro", createdAt: Date.now() }];
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(taken.calls).toBe(1);
    expect(client.createImport).toHaveBeenCalledTimes(1);
  });
});
