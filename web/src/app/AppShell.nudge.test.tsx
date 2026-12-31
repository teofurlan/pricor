import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  type ApiClient,
  type CombinedExportApiClient,
  type WorkspaceApiClient,
} from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import type { ServerConfig } from "../shared/api/types";
import { EXPORT_NUDGE_DISMISSED_KEY, SIGNED_IN_KEY } from "./signInNudge";
import { previewPage, session } from "../test/fixtures";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

type FullApi = ApiClient & CombinedExportApiClient & WorkspaceApiClient;

const ready = (id: string) =>
  session({ id, supplier_name: "Ferreteria", status: "ready_for_preview", answers: { currency: "ARS" } });
const approvedOf = (id: string) => ({ ...ready(id), status: "approved" as const, approved: true });

const HOSTED_CONFIG: ServerConfig = { model_provider: "gemini", demo: true, workspaces: true };
const LOCAL_CONFIG: ServerConfig = { model_provider: "ollama", demo: false, workspaces: false };

function fakeApi(config: ServerConfig, overrides: Partial<FullApi> = {}): FullApi {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn().mockResolvedValue(ready("s1")),
    getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")),
    setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")),
    setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")),
    preview: vi.fn().mockResolvedValue(previewPage()),
    approve: vi.fn().mockResolvedValue(approvedOf("s1")),
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    report: vi.fn(() => Promise.reject(new ApiError(409, "no_previous_import", "nothing to compare with"))),
    exportUrl: (id, format) => `/imports/${id}/export?format=${format}`,
    rejectedUrl: (id, format) => `/imports/${id}/rejected?format=${format}`,
    reportUrl: (id) => `/imports/${id}/report/export?format=csv`,
    config: vi.fn().mockResolvedValue(config),
    workspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/app#w=anon-token", account: null }),
    currentWorkspace: vi.fn().mockResolvedValue(null),
    claimWorkspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/app#w=anon-token", account: null }),
    downloadCombined: vi.fn().mockResolvedValue({ blob: new Blob(["x"]), fileName: "unificado.xlsx" }),
    ...overrides,
  };
}

function mount(api: ApiClient, language: "es" | "en" = "es") {
  return renderWithI18n(
    <ServerConfigProvider api={api}>
      <AppShell api={api} />
    </ServerConfigProvider>,
    language,
  );
}

async function startWith(files: File[]) {
  await userEvent.upload(await screen.findByLabelText("Archivo de la lista de precios"), files);
  await userEvent.click(screen.getByRole("button", { name: /^Iniciar/ }));
}

async function approveSingleFile() {
  await startWith([new File(["a"], "Ferreteria_lista.csv")]);
  await userEvent.click(await screen.findByRole("button", { name: "Aprobar y guardar" }));
  await screen.findByRole("link", { name: "Productos (XLSX)" });
}

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
});

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/app");
});

describe("gentle sign-in nudges (#52)", () => {
  it("shows the anonymous browser line and Sign in button in the header across Home and Upload, without the local-only sidebar note", async () => {
    const api = fakeApi(HOSTED_CONFIG, {
      activity: vi.fn().mockResolvedValue({ imports: [], changes: [] }),
    });
    mount(api, "es");

    expect(await screen.findByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso")).toBeInTheDocument();
    const signIn = screen.getByRole("link", { name: "Iniciar sesión" });
    expect(signIn).toHaveAttribute("href", "/ingresar");

    await userEvent.click(screen.getByRole("button", { name: "Cargar lista nueva" }));
    await screen.findByLabelText("Archivo de la lista de precios");
    expect(screen.getByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Iniciar sesión" })).toHaveAttribute("href", "/ingresar");
  });

  it("shows the post-export nudge inline once after the first products export and keeps it dismissed", async () => {
    const api = fakeApi(HOSTED_CONFIG);
    const view = mount(api, "es");
    await screen.findByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso");

    await approveSingleFile();

    // Neither before export nor after downloading rejected rows.
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Filas rechazadas (XLSX)" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();

    // First products export shows the inline non-blocking nudge with exact copy.
    await userEvent.click(screen.getByRole("link", { name: "Productos (XLSX)" }));
    const nudge = await screen.findByRole("complementary", { name: "Crear una cuenta" });
    expect(nudge).toHaveTextContent("Guardá a este proveedor para la próxima: creá tu cuenta");
    expect(screen.getByRole("link", { name: "creá tu cuenta" })).toHaveAttribute("href", "/ingresar");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // A second download does not duplicate the nudge.
    await userEvent.click(screen.getByRole("link", { name: "Productos (CSV)" }));
    expect(screen.getAllByRole("complementary", { name: "Crear una cuenta" })).toHaveLength(1);

    // Dismissing hides it and prevents reappearance on further downloads or future mounts.
    await userEvent.click(screen.getByRole("button", { name: "Descartar aviso" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
    expect(localStorage.getItem(EXPORT_NUDGE_DISMISSED_KEY)).toBe("1");

    await userEvent.click(screen.getByRole("link", { name: "Productos (CSV)" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();

    view.unmount();

    const nextApi = fakeApi(HOSTED_CONFIG);
    mount(nextApi, "es");
    await screen.findByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso");
    await approveSingleFile();
    await userEvent.click(screen.getByRole("link", { name: "Productos (XLSX)" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
  });

  it("keeps the nudge dismissed in memory during the session even when localStorage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const api = fakeApi(HOSTED_CONFIG);
    mount(api, "es");
    await screen.findByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso");
    await approveSingleFile();

    await userEvent.click(screen.getByRole("link", { name: "Productos (XLSX)" }));
    expect(await screen.findByRole("complementary", { name: "Crear una cuenta" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Descartar aviso" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("link", { name: "Productos (CSV)" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
  });

  it("shows the nudge once after a combined products download (not combined rejected)", async () => {
    const api = fakeApi(HOSTED_CONFIG, {
      createImport: vi.fn().mockResolvedValueOnce(ready("s1")).mockResolvedValueOnce(ready("s2")),
      approve: vi.fn().mockResolvedValueOnce(approvedOf("s1")).mockResolvedValueOnce(approvedOf("s2")),
    });
    mount(api, "es");
    await screen.findByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso");

    await startWith([new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme.xlsx")]);
    await userEvent.click(await screen.findByRole("button", { name: "Aprobar y guardar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Revisar el siguiente archivo (2 de 2)" }));
    await userEvent.click(await screen.findByRole("button", { name: "Aprobar y guardar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ver el resumen" }));

    await userEvent.click(await screen.findByRole("button", { name: "Descargar rechazados unificados" }));
    await waitFor(() => expect(api.downloadCombined).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Descargar archivo unificado" }));
    expect(await screen.findByRole("complementary", { name: "Crear una cuenta" })).toHaveTextContent(
      "Guardá a este proveedor para la próxima: creá tu cuenta",
    );

    await userEvent.click(screen.getByRole("button", { name: "Descartar aviso" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
  }, 30000);

  it("does not consume the nudge if the user leaves the queue summary before a combined download finishes", async () => {
    let resolveDownload!: (value: { blob: Blob; fileName: string }) => void;
    const pendingDownload = new Promise<{ blob: Blob; fileName: string }>((resolve) => {
      resolveDownload = resolve;
    });
    const api = fakeApi(HOSTED_CONFIG, {
      createImport: vi
        .fn()
        .mockResolvedValueOnce(ready("s1"))
        .mockResolvedValueOnce(ready("s2"))
        .mockResolvedValueOnce(ready("s3")),
      approve: vi
        .fn()
        .mockResolvedValueOnce(approvedOf("s1"))
        .mockResolvedValueOnce(approvedOf("s2"))
        .mockResolvedValueOnce(approvedOf("s3")),
      downloadCombined: vi.fn().mockReturnValueOnce(pendingDownload),
    });
    mount(api, "es");
    await screen.findByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso");

    await startWith([new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme.xlsx")]);
    await userEvent.click(await screen.findByRole("button", { name: "Aprobar y guardar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Revisar el siguiente archivo (2 de 2)" }));
    await userEvent.click(await screen.findByRole("button", { name: "Aprobar y guardar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ver el resumen" }));

    await userEvent.click(await screen.findByRole("button", { name: "Descargar archivo unificado" }));
    await waitFor(() => expect(api.downloadCombined).toHaveBeenCalledTimes(1));

    // User resets to Upload before the combined download finishes.
    await userEvent.click(screen.getByRole("button", { name: "Cargar lista" }));
    await screen.findByLabelText("Archivo de la lista de precios");

    resolveDownload({ blob: new Blob(["x"]), fileName: "unificado.xlsx" });
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalledTimes(1));

    expect(localStorage.getItem(EXPORT_NUDGE_DISMISSED_KEY)).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();

    // The next real export can still show the one-time nudge.
    await approveSingleFile();
    await userEvent.click(screen.getByRole("link", { name: "Productos (XLSX)" }));
    expect(await screen.findByRole("complementary", { name: "Crear una cuenta" })).toHaveTextContent(
      "Guardá a este proveedor para la próxima: creá tu cuenta",
    );
  }, 30000);

  it("shows no nudges at all to signed-in users", async () => {
    const api = fakeApi(HOSTED_CONFIG, {
      workspace: vi.fn().mockResolvedValue({
        link: "https://pricor.test/app#w=signed-in",
        account: { email: "ada@example.com" },
      }),
    });
    mount(api, "es");

    await screen.findByText(/ada@example\.com/);
    expect(screen.queryByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Iniciar sesión" })).not.toBeInTheDocument();

    await approveSingleFile();
    await userEvent.click(screen.getByRole("link", { name: "Productos (XLSX)" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
    expect(localStorage.getItem(EXPORT_NUDGE_DISMISSED_KEY)).toBeNull();
  });

  it("holds the strip's space while the workspace opens, so Inicio does not move", async () => {
    const api = fakeApi(HOSTED_CONFIG, {
      workspace: vi.fn(() => new Promise<never>(() => {})),
    });
    const view = mount(api, "es");

    await waitFor(() => expect(api.workspace).toHaveBeenCalled());
    expect(view.container.querySelector(".app-topbar--reserved")).not.toBeNull();
    expect(screen.getByRole("main")).toBeInTheDocument();
  });

  it("holds no space in a browser that last opened the app with an account", async () => {
    localStorage.setItem(SIGNED_IN_KEY, "1");
    const api = fakeApi(HOSTED_CONFIG, {
      workspace: vi.fn(() => new Promise<never>(() => {})),
    });
    const view = mount(api, "es");

    await waitFor(() => expect(api.workspace).toHaveBeenCalled());
    expect(view.container.querySelector(".app-topbar")).toBeNull();
  });

  it("remembers an account, and forgets it for an anonymous visit", async () => {
    const api = fakeApi(HOSTED_CONFIG, {
      workspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/app#w=anon-token", account: { email: "ana@example.com" } }),
    });
    const view = mount(api, "es");
    await waitFor(() => expect(localStorage.getItem(SIGNED_IN_KEY)).toBe("1"));
    expect(view.container.querySelector(".app-topbar")).toBeNull();
    view.unmount();

    mount(fakeApi(HOSTED_CONFIG), "es");
    await waitFor(() => expect(localStorage.getItem(SIGNED_IN_KEY)).toBeNull());
  });

  it("does not show anonymous nudges if workspace status fails to load", async () => {
    const api = fakeApi(HOSTED_CONFIG, {
      workspace: vi.fn().mockRejectedValue(new ApiError(500, "internal_error", "boom")),
    });
    mount(api, "es");

    await screen.findByLabelText("Archivo de la lista de precios");
    await waitFor(() => expect(api.workspace).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Iniciar sesión" })).not.toBeInTheDocument();
  });

  it("shows no sign-in nudges without workspaces", async () => {
    const api = fakeApi(LOCAL_CONFIG);
    mount(api, "es");

    await screen.findByLabelText("Archivo de la lista de precios");
    expect(screen.queryByText("Tu trabajo solo se abre en este navegador y se borra tras 90 días sin uso")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Iniciar sesión" })).not.toBeInTheDocument();

    await approveSingleFile();
    await userEvent.click(screen.getByRole("link", { name: "Productos (XLSX)" }));
    expect(screen.queryByRole("complementary", { name: "Crear una cuenta" })).not.toBeInTheDocument();
  });
});
