import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const LINK = "https://pricor.test/#w=AbCdEf";
const TOKEN = "A".repeat(43);
const unreachable = () => new ApiError(0, "network_error", "The Pricor server cannot be reached.");
const xlsx = (name: string) => new File([name], name);

/**
 * A hosted server as a first visit finds it: imports and sheet listings are refused with
 * `workspace_required` until a `GET /workspace` has answered and left its cookie.
 */
function firstVisit(overrides: Record<string, unknown> = {}) {
  const server = { cookie: false };
  const pending: Array<{ resolve(): void; reject(): void }> = [];
  const guarded = (answer: () => Promise<unknown>) =>
    vi.fn(() => (server.cookie ? answer() : Promise.reject(new ApiError(401, "workspace_required", "open the app first"))));
  const client = {
    config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true, workspaces: true }),
    workspace: vi.fn(() => new Promise((resolve, reject) => {
      pending.push({
        resolve: () => { server.cookie = true; resolve({ link: LINK }); },
        reject: () => reject(unreachable()),
      });
    })),
    listSheets: guarded(() => Promise.resolve(["Lista", "Ofertas"])),
    // An import that got through stays in progress: these tests are about when it is sent.
    createImport: guarded(() => new Promise(() => {})),
    ...overrides,
  };
  renderWithI18n(
    <ServerConfigProvider api={client as unknown as ApiClient}><AppShell api={client as unknown as ApiClient} /></ServerConfigProvider>,
    "en",
  );
  return { client, server, pending };
}

const choose = (...files: File[]) => userEvent.upload(document.querySelector("input[type=file]") as HTMLInputElement, files);
const start = async (name: RegExp) => userEvent.click(await screen.findByRole("button", { name }));

beforeEach(() => window.history.replaceState(null, "", "/app"));
afterEach(() => vi.restoreAllMocks());

describe("importing before the private workspace exists", () => {
  it("lets the visitor choose files right away and sends nothing until the workspace answers", async () => {
    const { client, pending } = firstVisit();
    await waitFor(() => expect(pending).toHaveLength(1));

    await choose(xlsx("a.xlsx"));
    // The file shows as being read, so it cannot be started yet.
    expect(await screen.findByRole("button", { name: /start import/i })).toBeDisabled();
    expect(client.listSheets).not.toHaveBeenCalled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await act(async () => pending[0].resolve());
    await waitFor(() => expect(screen.getByRole("button", { name: /start import/i })).toBeEnabled());
    await start(/start import/i);
    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    expect(client.workspace).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    ["a single import", ["a.xlsx"]],
    ["a queue of files", ["a.xlsx", "b.xlsx"]],
  ])("holds %s started while the workspace is asked for again, showing the working state", async (_, names) => {
    const { client, pending } = firstVisit({ downloadCombined: vi.fn() });
    await waitFor(() => expect(pending).toHaveLength(1));
    await act(async () => pending[0].reject());
    await choose(...names.map(xlsx));
    await waitFor(() => expect(pending).toHaveLength(2));
    await act(async () => pending[1].reject());

    await start(/start|import/i);
    await waitFor(() => expect(pending).toHaveLength(3));
    expect(screen.getAllByText("Processing the list… this can take up to a minute.").length).toBeGreaterThan(0);
    expect(client.createImport).not.toHaveBeenCalled();

    await act(async () => pending[2].resolve());
    // Only the first file is sent: it went through, so the queue did not mark it as failed and move on.
    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    expect(client.createImport).toHaveBeenCalledWith(expect.objectContaining({ file: expect.objectContaining({ name: "a.xlsx" }) }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("holds the sheet listing until the workspace answers", async () => {
    const { client, pending } = firstVisit();
    await waitFor(() => expect(pending).toHaveLength(1));

    await choose(xlsx("a.xlsx"));
    expect(client.listSheets).not.toHaveBeenCalled();

    await act(async () => pending[0].resolve());
    expect(await screen.findByRole("option", { name: "Ofertas" })).toBeInTheDocument();
    expect(screen.queryByText(/reload the page/i)).not.toBeInTheDocument();
  });

  it("asks for the workspace once more when the first request failed, once for all the files waiting", async () => {
    const { client, pending } = firstVisit({ downloadCombined: vi.fn() });
    await waitFor(() => expect(pending).toHaveLength(1));
    await act(async () => pending[0].reject());

    await choose(xlsx("a.xlsx"), xlsx("b.xlsx"));
    await waitFor(() => expect(client.workspace).toHaveBeenCalledTimes(2));
    expect(client.listSheets).not.toHaveBeenCalled();

    await act(async () => pending[1].resolve());
    await waitFor(() => expect(client.listSheets).toHaveBeenCalledTimes(2));
    expect(client.workspace).toHaveBeenCalledTimes(2);
  });

  it("names the real problem when the workspace cannot be opened, and a new try works without reloading", async () => {
    const { client, pending } = firstVisit();
    await waitFor(() => expect(pending).toHaveLength(1));
    await act(async () => pending[0].reject());

    await choose(new File(["x"], "a.csv", { type: "text/csv" }));
    // The sheet listing asks again and fails too; the file stays chosen and can still be started.
    await waitFor(() => expect(pending).toHaveLength(2));
    await act(async () => pending[1].reject());
    await start(/start import/i);
    await waitFor(() => expect(pending).toHaveLength(3));
    await act(async () => pending[2].reject());

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't connect to Pricor/i);
    expect(client.createImport).not.toHaveBeenCalled();

    await start(/start import/i);
    await waitFor(() => expect(pending).toHaveLength(4));
    await act(async () => pending[3].resolve());
    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not hold an import while the switch question of a personal link is open: that browser has a workspace", async () => {
    window.history.replaceState(null, "", `/app#w=${TOKEN}`);
    const { client, server } = firstVisit({
      currentWorkspace: vi.fn().mockResolvedValue({ link: LINK }),
      claimWorkspace: vi.fn(),
      listSheets: vi.fn().mockResolvedValue([]),
    });
    server.cookie = true;
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();

    await choose(xlsx("a.xlsx"));
    await start(/start import/i);
    await waitFor(() => expect(client.createImport).toHaveBeenCalledTimes(1));
  });
});
