import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import type { SessionState, UnfinishedImport } from "../shared/api/types";
import { column, question, session } from "../test/fixtures";
import { renderWithI18n } from "../test/render";
import { unfinished, unfinishedApi } from "../test/unfinished";
import { AppShell } from "./AppShell";

const section = () => screen.findByRole("region", { name: "Unfinished imports" });
const resumeButton = (supplier = "Ferreteria Ejemplo") => screen.findByRole("button", { name: `Resume: ${supplier}, lista.csv` });
const discardButton = (supplier = "Ferreteria Ejemplo") => screen.findByRole("button", { name: `Discard: ${supplier}, lista.csv` });

const two = [unfinished(), unfinished({ id: "s2", supplier_name: "Bulonera", status: "ready_for_preview" })];
const listing = (...replies: UnfinishedImport[][]) => {
  const mock = vi.fn();
  for (const reply of replies) mock.mockResolvedValueOnce(reply);
  return mock.mockResolvedValue(replies[replies.length - 1]);
};
const open = (api: ApiClient) => renderWithI18n(<AppShell api={api} />);

describe("Unfinished imports on Home", () => {
  beforeEach(() => localStorage.clear());

  it("lists supplier, file, stopping step and last change, also with nothing approved", async () => {
    // Noon in whatever time zone runs the test, since the date is shown in local time.
    const updated_at = new Date(2026, 11, 20, 12).toISOString();
    open(unfinishedApi({ listUnfinishedImports: listing(two.map((item) => ({ ...item, updated_at }))) }));
    const region = await section();
    const rows = within(region).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Ferreteria Ejemplo");
    expect(rows[0]).toHaveTextContent("lista.csv");
    expect(rows[0]).toHaveTextContent("Stopped at: Questions");
    expect(rows[0]).toHaveTextContent("Last change: 20/12/2026");
    expect(rows[1]).toHaveTextContent("Stopped at: Review and sign");
    expect(screen.getByRole("region", { name: "How it works" })).toBeInTheDocument();
  });

  it("does not invite to load a first list when one is already halfway", async () => {
    open(unfinishedApi({ listUnfinishedImports: listing(two) }));
    await section();
    expect(screen.queryByText("Load your first price list to get started.")).toBeNull();
  });

  it("renders nothing when there are none", async () => {
    const api = unfinishedApi();
    open(api);
    await screen.findByRole("region", { name: "How it works" });
    expect(api.listUnfinishedImports).toHaveBeenCalled();
    expect(screen.queryByRole("region", { name: "Unfinished imports" })).toBeNull();
  });

  it("shows 5 and the rest on request", async () => {
    const many = Array.from({ length: 7 }, (_, n) => unfinished({ id: `s${n}`, supplier_name: `Supplier ${n}` }));
    open(unfinishedApi({ listUnfinishedImports: listing(many) }));
    const region = await section();
    expect(within(region).getAllByRole("listitem")).toHaveLength(5);
    await userEvent.click(within(region).getByRole("button", { name: "Show all (7)" }));
    expect(within(region).getAllByRole("listitem")).toHaveLength(7);
    await userEvent.click(within(region).getByRole("button", { name: "Show fewer" }));
    expect(within(region).getAllByRole("listitem")).toHaveLength(5);
  });

  it("says its own request failed, offers a retry and leaves the rest of Home working", async () => {
    const list = vi.fn().mockRejectedValueOnce(new Error("boom")).mockResolvedValue(two);
    open(unfinishedApi({ listUnfinishedImports: list }));
    const region = await section();
    expect(within(region).getByRole("alert")).toHaveTextContent("We could not load your unfinished imports.");
    expect(screen.getByRole("region", { name: "How it works" })).toBeInTheDocument();
    await userEvent.click(within(region).getByRole("button", { name: "Retry" }));
    expect(await resumeButton()).toBeInTheDocument();
  });

  it("waits for the workspace before asking for anything, and asks once it is ready", async () => {
    let settle!: () => void;
    const workspace = vi.fn(() => new Promise((resolve) => { settle = () => resolve({ link: "https://pricor.test/app#w=x", account: null }); }));
    const config = { model_provider: "gemini", demo: true, workspaces: true };
    const api = unfinishedApi({
      listUnfinishedImports: listing(two), config: vi.fn().mockResolvedValue(config), workspace, currentWorkspace: vi.fn().mockResolvedValue(null),
    } as Partial<ApiClient>);
    renderWithI18n(<ServerConfigProvider api={api}><AppShell api={api} /></ServerConfigProvider>);
    await waitFor(() => expect(workspace).toHaveBeenCalled());
    expect(api.listUnfinishedImports).not.toHaveBeenCalled();
    expect(api.activity).not.toHaveBeenCalled();
    settle();
    expect(await resumeButton()).toBeInTheDocument();
    expect(api.listUnfinishedImports).toHaveBeenCalledTimes(1);
    expect(api.activity).toHaveBeenCalledTimes(1);
  });

  it("does not bring back a discarded row when an older list arrives later", async () => {
    let finish!: (value: UnfinishedImport[]) => void;
    const third = unfinished({ id: "s3", supplier_name: "Pinturas" });
    const list = vi.fn()
      .mockResolvedValueOnce([...two, third])
      .mockImplementationOnce(() => new Promise<UnfinishedImport[]>((resolve) => { finish = resolve; }));
    const discardImport = vi.fn().mockRejectedValueOnce(new ApiError(404, "import_not_found", "no")).mockResolvedValue(undefined);
    open(unfinishedApi({ listUnfinishedImports: list, discardImport }));
    await userEvent.click(await discardButton());
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    await userEvent.click(await discardButton("Bulonera"));
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /Resume: Bulonera/ })).toBeNull());
    finish([two[1], { ...third, supplier_name: "Pinturas del Sur" }]);
    expect(await resumeButton("Pinturas del Sur")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Resume: Bulonera/ })).toBeNull();
  });

  it("asks before discarding, and Cancel goes back to the Discard button", async () => {
    const api = unfinishedApi({ listUnfinishedImports: listing(two) });
    open(api);
    await userEvent.click(await discardButton());
    const confirm = screen.getByRole("group", { name: "Discard this import? This cannot be undone." });
    expect(within(confirm).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await userEvent.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(await discardButton()).toHaveFocus();
    expect(api.discardImport).not.toHaveBeenCalled();
  });

  it("removes the discarded row and moves focus to the next one", async () => {
    const api = unfinishedApi({ listUnfinishedImports: listing(two) });
    open(api);
    await userEvent.click(await discardButton());
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(async () => expect(await resumeButton("Bulonera")).toHaveFocus());
    expect(api.discardImport).toHaveBeenCalledWith("s1");
    expect(screen.queryByRole("button", { name: /Resume: Ferreteria/ })).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Import discarded.");
  });

  it("drops the section and focuses the page title after the last one is discarded", async () => {
    open(unfinishedApi({ listUnfinishedImports: listing([unfinished()]) }));
    await userEvent.click(await discardButton());
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Unfinished imports" })).toBeNull());
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  });

  it("keeps the row and says so when discarding fails", async () => {
    const discardImport = vi.fn().mockRejectedValue(new ApiError(500, "boom", "no"));
    open(unfinishedApi({ listUnfinishedImports: listing(two), discardImport }));
    await userEvent.click(await discardButton());
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not discard it. Try again.");
    expect(within(await section()).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Yes, discard" })).toBeEnabled();
  });

  it.each([
    [404, "import_not_found", "That import no longer exists."],
    [409, "already_approved", "That import is already signed. You can find it in your approved lists."],
  ])("drops the row when discarding answers %s", async (status, code, message) => {
    const discardImport = vi.fn().mockRejectedValue(new ApiError(status, code, "no"));
    open(unfinishedApi({ listUnfinishedImports: listing(two, [two[1]]), discardImport }));
    await userEvent.click(await discardButton());
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByRole("button", { name: /Resume: Ferreteria/ })).toBeNull();
  });
});

const header = session({
  status: "header_choice_required",
  columns: [],
  header: { row_index: null, confidence: 0.4, ambiguous: true, candidates: [{ row_index: 0, file_row: 1, cells: ["Codigo", "Precio"] }] },
});
const columns = session({
  status: "role_confirmation_required",
  columns: [column({ index: 0 }), column({ index: 2, header: "Precio", role: null, decided_by: null, samples: ["10"] })],
});
const asking = session({ status: "questions_pending", questions: [question()] });
const fx = session({ status: "fx_rate_required" });
const ready = session({ status: "ready_for_preview", answers: { currency: "ARS" } });

describe("Resuming an unfinished import", () => {
  beforeEach(() => localStorage.clear());

  const resumeWith = async (state: SessionState, extra: Partial<ApiClient> = {}) => {
    const api = unfinishedApi({
      listUnfinishedImports: listing([unfinished({ status: state.status })]),
      getImport: vi.fn().mockResolvedValue(state),
      ...extra,
    });
    open(api);
    await userEvent.click(await resumeButton());
    return api;
  };

  it.each([
    [header, "Where do the column names start?"],
    [columns, "What is in each column?"],
    [asking, "Pricing rules for this list"],
    [fx, "Pricing rules for this list"],
    [ready, "Everything is ready to sign"],
  ])("opens at the step of the status (%#)", async (state, title) => {
    const api = await resumeWith(state);
    const heading = await screen.findByRole("heading", { level: 1, name: title });
    expect(heading).toHaveFocus();
    expect(api.getImport).toHaveBeenCalledWith("s1");
    expect(api.createImport).not.toHaveBeenCalled();
  });

  it("does not count as a new import in the funnel", async () => {
    const recordEvent = vi.fn().mockResolvedValue(undefined);
    await resumeWith(asking, { recordEvent } as Partial<ApiClient>);
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    expect(recordEvent.mock.calls.map(([event]) => event)).not.toContain("import_started");
  });

  it("shows the answered questions so they can be changed", async () => {
    const answer = vi.fn().mockResolvedValue({ ...ready, answers: { currency: "USD" } });
    const answered = { ...ready, answered_questions: [question()] };
    await resumeWith(answered, { answer });
    await userEvent.click(await screen.findByRole("button", { name: /^Change/ }));
    await userEvent.click(await screen.findByRole("button", { name: /US dollars/ }));
    await waitFor(() => expect(answer).toHaveBeenCalledWith("s1", "currency", "USD"));
  });

  it("shows the columns step in the route back when the user had set a column", async () => {
    const edited = { ...asking, columns: [column({ decided_by: "user" })] };
    await resumeWith(edited);
    await userEvent.click(await screen.findByRole("button", { name: "← Previous step" }));
    expect(await screen.findByRole("button", { name: "Confirm columns" })).toBeInTheDocument();
  });

  it.each([
    ["is gone", vi.fn().mockRejectedValue(new ApiError(404, "import_not_found", "no")), "That import no longer exists."],
    ["was approved", vi.fn().mockResolvedValue({ ...ready, status: "approved", approved: true }), "That import is already signed. You can find it in your approved lists."],
  ])("stays on Home, explains and reloads when the import %s", async (_name, getImport, message) => {
    const list = listing([unfinished()], []);
    open(unfinishedApi({ listUnfinishedImports: list, getImport }));
    await userEvent.click(await resumeButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(alert).toHaveFocus();
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("button", { name: "Load a new list" })).toBeInTheDocument();
  });

  it("says it could not open it on another failure", async () => {
    await resumeWith(asking, { getImport: vi.fn().mockRejectedValue(new ApiError(500, "boom", "no")) });
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not open it. Try again.");
    expect(await resumeButton()).toBeEnabled();
  });

  it("opens once on a double click", async () => {
    let finish!: (value: SessionState) => void;
    const getImport = vi.fn(() => new Promise<SessionState>((resolve) => { finish = resolve; }));
    await resumeWith(asking, { getImport });
    await userEvent.click(await resumeButton());
    expect(getImport).toHaveBeenCalledTimes(1);
    finish(asking);
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
  });

  it("ignores a resume that arrives after the user started something else", async () => {
    let finish!: (value: SessionState) => void;
    const getImport = vi.fn(() => new Promise<SessionState>((resolve) => { finish = resolve; }));
    await resumeWith(asking, { getImport });
    await userEvent.click(screen.getByRole("button", { name: "Load a new list" }));
    finish(asking);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.getByLabelText("Price list file")).toBeInTheDocument();
    expect(screen.queryByText("Ferreteria Ejemplo")).toBeNull();
  });

  async function importAndGoHome(extra: Partial<ApiClient>, files: File[]) {
    const api = unfinishedApi({ createImport: vi.fn().mockResolvedValue(asking), ...extra });
    open(api);
    await userEvent.click(await screen.findByRole("button", { name: "Load a new list" }));
    await userEvent.upload(screen.getByLabelText("Price list file"), files);
    if (files.length === 1) await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Ferreteria Ejemplo");
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("button", { name: "Home" }));
    return api;
  }
  const queued = () => [new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme.xlsx")];

  it("goes back to the import already in memory at the step it was on", async () => {
    const api = await importAndGoHome({
      listUnfinishedImports: listing([unfinished()]), getImport: vi.fn().mockResolvedValue(asking),
    }, queued());
    await userEvent.click(await resumeButton());
    expect(await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" })).toHaveFocus();
    expect(api.getImport).toHaveBeenCalledWith("s1");
    expect(screen.getByText("acme.xlsx")).toBeInTheDocument();
  });

  it("shows what another tab changed in the import in memory, and keeps the queue", async () => {
    const getImport = vi.fn().mockResolvedValue({ ...ready, answered_questions: [question()] });
    await importAndGoHome({ listUnfinishedImports: listing([unfinished()]), getImport }, queued());
    await userEvent.click(await resumeButton());
    expect(await screen.findByRole("heading", { level: 1, name: "Everything is ready to sign" })).toBeInTheDocument();
    expect(screen.getByText("acme.xlsx")).toBeInTheDocument();
  });

  it.each([
    ["gone", vi.fn().mockRejectedValue(new ApiError(404, "import_not_found", "no")), "That import no longer exists."],
    ["approved", vi.fn().mockResolvedValue({ ...ready, status: "approved", approved: true }), "That import is already signed. You can find it in your approved lists."],
  ])("does not open the copy in memory of an import %s in another tab, and keeps the queue", async (_name, getImport, message) => {
    await importAndGoHome({ listUnfinishedImports: listing([unfinished()], [unfinished()], []), getImport }, queued());
    await userEvent.click(await resumeButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("button", { name: "Upload list" }));
    expect(await screen.findByText("acme.xlsx")).toBeInTheDocument();
  });

  it("lets the queue go on after its current file was approved in another tab", async () => {
    const getImport = vi.fn().mockResolvedValue({ ...ready, status: "approved", approved: true });
    await importAndGoHome({ listUnfinishedImports: listing([unfinished()], [unfinished()], []), getImport }, queued());
    await userEvent.click(await resumeButton());
    await screen.findByRole("alert");
    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("button", { name: "Upload list" }));
    expect(await screen.findByRole("button", { name: "Review the next file (2 of 2)" })).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Files" })).getByText("Approved")).toBeInTheDocument();
  });

  it("warns before resuming another import would drop the files waiting in the queue", async () => {
    const getImport = vi.fn().mockResolvedValue({ ...ready, id: "s2", supplier_name: "Bulonera" });
    const api = await importAndGoHome({ listUnfinishedImports: listing(two), getImport }, queued());
    await userEvent.click(await resumeButton("Bulonera"));
    const confirm = screen.getByRole("group", { name: "Files still waiting in the queue will be dropped." });
    expect(api.getImport).not.toHaveBeenCalled();
    await userEvent.click(within(confirm).getByRole("button", { name: "Resume anyway" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Everything is ready to sign" })).toBeInTheDocument();
    expect(screen.queryByText("acme.xlsx")).toBeNull();
  });

  it("clears the flow when the import in memory is discarded", async () => {
    await importAndGoHome({ listUnfinishedImports: listing([unfinished()]) }, queued());
    await userEvent.click(await discardButton());
    expect(screen.getByText("Files still waiting in the queue are dropped too.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Unfinished imports" })).toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "Load a new list" }));
    expect(await screen.findByLabelText("Price list file")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.queryByText("Ferreteria Ejemplo")).toBeNull();
  });
});
