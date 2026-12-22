import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type CombinedExportApiClient } from "../../shared/api/client";
import type { SessionState } from "../../shared/api/types";
import { column, question, session } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { unfinished, unfinishedApi } from "../../test/unfinished";
import { AppShell } from "../../app/AppShell";

const asking = session({ status: "questions_pending", questions: [question()] });
const ready = session({ status: "ready_for_preview", answers: { currency: "ARS" } });
const needsColumns = session({
  status: "role_confirmation_required",
  columns: [column({ index: 0 }), column({ index: 2, header: "Precio", role: null, decided_by: null, samples: ["10"] })],
});
const needsHeader = session({
  status: "header_choice_required",
  columns: [],
  header: { row_index: null, confidence: 0.4, ambiguous: true, candidates: [{ row_index: 0, file_row: 1, cells: ["Codigo", "Precio"] }] },
});

const pauseButton = () => screen.queryByRole("button", { name: "Continue later" });
const home = () => screen.findByRole("button", { name: "Load a new list" });

/** Opens the app on Home, goes to the upload step and imports one or more files. */
async function start(api: ApiClient, files: File[] = [new File(["a,b"], "lista.csv")]) {
  renderWithI18n(<AppShell api={api} />);
  await userEvent.click(await home());
  await userEvent.upload(screen.getByLabelText("Price list file"), files);
  if (files.length === 1) await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Ferreteria Ejemplo");
  await userEvent.click(screen.getByRole("button", { name: "Start import" }));
}

const api = (created: SessionState, extra: Partial<ApiClient & CombinedExportApiClient> = {}) =>
  unfinishedApi({ createImport: vi.fn().mockResolvedValue(created), ...extra });

it("leaves out the reason line of a question that came back without one", async () => {
  await start(api(session({ status: "questions_pending", questions: [question({ reason: "" })] })));
  await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
  expect(screen.queryByText(/^Why we ask/)).toBeNull();
});

describe("Continue later", () => {
  it.each([
    ["header", needsHeader, "Where do the column names start?"],
    ["columns", needsColumns, "What is in each column?"],
    ["questions", asking, "Pricing rules for this list"],
    ["remito", ready, "Everything is ready to sign"],
  ])("leaves from the %s step for Home without asking", async (_name, created, title) => {
    await start(api(created));
    await screen.findByRole("heading", { level: 1, name: title });
    await userEvent.click(pauseButton()!);
    expect(await home()).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    // The flow was cleared: going to upload again starts clean, with no "leave this import?".
    await userEvent.click(screen.getByRole("button", { name: "Load a new list" }));
    expect(await screen.findByLabelText("Price list file")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.queryByText("Ferreteria Ejemplo")).toBeNull();
  });

  it("is offered on the row-by-row preview too, and not on upload or once approved", async () => {
    const approve = vi.fn().mockResolvedValue({ ...ready, status: "approved", approved: true });
    renderWithI18n(<AppShell api={api(ready, { approve })} />);
    await userEvent.click(await home());
    expect(pauseButton()).toBeNull();
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a,b"], "lista.csv"));
    await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Ferreteria Ejemplo");
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    await userEvent.click(await screen.findByRole("button", { name: "See row by row" }));
    expect(pauseButton()).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Back to the summary" }));
    await userEvent.click(await screen.findByRole("button", { name: "Sign and save" }));
    await screen.findByRole("heading", { level: 1, name: "Signed. The new costs are saved." });
    expect(pauseButton()).toBeNull();
  });

  it("is hidden when the client cannot list unfinished imports", async () => {
    await start(api(asking, { listUnfinishedImports: undefined, discardImport: undefined }));
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    expect(pauseButton()).toBeNull();
  });

  it("waits for an answer still being saved before leaving", async () => {
    let finish!: (value: SessionState) => void;
    const answer = vi.fn(() => new Promise<SessionState>((resolve) => { finish = resolve; }));
    await start(api(asking, { answer }));
    await userEvent.click(await screen.findByRole("button", { name: /Argentine pesos/ }));
    await userEvent.click(pauseButton()!);
    expect(screen.queryByRole("button", { name: "Load a new list" })).toBeNull();
    finish(ready);
    expect(await home()).toBeInTheDocument();
  });

  it("stays in the step with the error when an answer in flight fails", async () => {
    let fail!: (reason: unknown) => void;
    const answer = vi.fn(() => new Promise<SessionState>((_resolve, reject) => { fail = reject; }));
    await start(api(asking, { answer }));
    await userEvent.click(await screen.findByRole("button", { name: /Argentine pesos/ }));
    await userEvent.click(pauseButton()!);
    fail(new ApiError(500, "boom", "The answer was not saved."));
    expect(await screen.findByRole("alert")).toHaveTextContent("The answer was not saved.");
    await waitFor(() => expect(pauseButton()).toBeEnabled());
    expect(screen.queryByRole("button", { name: "Load a new list" })).toBeNull();
    expect(screen.getByRole("button", { name: /Argentine pesos/ })).toBeInTheDocument();
  });

  it("saves the unconfirmed column edits before leaving", async () => {
    const setRoles = vi.fn().mockResolvedValue(asking);
    await start(api(needsColumns, { setRoles }));
    await userEvent.click(await screen.findByRole("button", { name: "⊘ Ignore" }));
    await userEvent.click(pauseButton()!);
    expect(await home()).toBeInTheDocument();
    expect(setRoles).toHaveBeenCalledWith("s1", { 2: "ignore" });
  });

  it("does not save roles when nothing was edited", async () => {
    const setRoles = vi.fn();
    await start(api(needsColumns, { setRoles }));
    await screen.findByRole("button", { name: "Confirm columns" });
    await userEvent.click(pauseButton()!);
    expect(await home()).toBeInTheDocument();
    expect(setRoles).not.toHaveBeenCalled();
  });

  it("keeps the step and the edits when saving them fails", async () => {
    const setRoles = vi.fn().mockRejectedValue(new ApiError(500, "boom", "The roles were not saved."));
    await start(api(needsColumns, { setRoles }));
    await userEvent.click(await screen.findByRole("button", { name: "⊘ Ignore" }));
    await userEvent.click(pauseButton()!);
    expect(await screen.findByRole("alert")).toHaveTextContent("The roles were not saved.");
    expect(screen.getByRole("button", { name: "Confirm columns" })).toBeEnabled();
  });

  it("goes Home but keeps a queue with files still waiting", async () => {
    const files = [new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme-semana-3.xlsx")];
    const createImport = vi.fn().mockResolvedValue(asking);
    await start(unfinishedApi({ createImport }), files);
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    await userEvent.click(pauseButton()!);
    await home();
    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("button", { name: "Upload list" }));
    expect(await screen.findByRole("alertdialog")).toHaveTextContent("Files not processed yet are dropped");
    expect(screen.getByText(/acme-semana-3/)).toBeInTheDocument();
  });

  it("keeps the queue on its last file too, so the approved ones can still be downloaded together", async () => {
    const files = [new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme-semana-3.xlsx")];
    const createImport = vi.fn().mockResolvedValueOnce(ready).mockResolvedValueOnce(session({ ...asking, id: "s2" }));
    const approve = vi.fn().mockResolvedValue(session({ ...ready, status: "approved", approved: true }));
    await start(unfinishedApi({ createImport, approve }), files);
    await userEvent.click(await screen.findByRole("button", { name: "Sign and save" }));
    await userEvent.click(await screen.findByRole("button", { name: "Review the next file (2 of 2)" }));
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    await userEvent.click(pauseButton()!);
    await home();
    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("button", { name: "Upload list" }));
    expect(await screen.findByRole("alertdialog")).not.toHaveTextContent("Files not processed yet");
    expect(within(screen.getByRole("list", { name: "Files" })).getByText("Approved")).toBeInTheDocument();
  });

  it("warns before losing the combined download of a queue paused on its last file", async () => {
    const files = [new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme-semana-3.xlsx")];
    const createImport = vi.fn().mockResolvedValueOnce(ready).mockResolvedValueOnce(session({ ...asking, id: "s2" }));
    const approve = vi.fn().mockResolvedValue(session({ ...ready, status: "approved", approved: true }));
    const listUnfinishedImports = vi.fn().mockResolvedValue([
      unfinished({ id: "s2", supplier_name: "Acme" }), unfinished({ id: "s9", supplier_name: "Bulonera" }),
    ]);
    const client = unfinishedApi({ createImport, approve, listUnfinishedImports });
    await start(client, files);
    await userEvent.click(await screen.findByRole("button", { name: "Sign and save" }));
    await userEvent.click(await screen.findByRole("button", { name: "Review the next file (2 of 2)" }));
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    await userEvent.click(pauseButton()!);
    const lost = /can no longer be downloaded as one file/;
    await userEvent.click(await screen.findByRole("button", { name: "Resume: Bulonera, lista.csv" }));
    expect(screen.getByRole("group", { name: lost })).toBeInTheDocument();
    expect(client.getImport).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await userEvent.click(screen.getByRole("button", { name: "Discard: Acme, lista.csv" }));
    expect(screen.getByText(lost)).toBeInTheDocument();
    expect(screen.queryByText("Files still waiting in the queue are dropped too.")).toBeNull();
  });

  it("cannot sign from Home with the keyboard after pausing a queue", async () => {
    const files = [new File(["a"], "Ferreteria_lista.csv"), new File(["b"], "acme-semana-3.xlsx")];
    const approve = vi.fn().mockResolvedValue(session({ ...ready, status: "approved", approved: true }));
    await start(api(ready, { approve }), files);
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign and save" })).toBeEnabled());
    await userEvent.click(pauseButton()!);
    await home();
    await userEvent.keyboard("{Control>}{Enter}{/Control}");
    expect(approve).not.toHaveBeenCalled();
  });

  it("takes no more column edits while it saves the ones made", async () => {
    let finish!: (value: SessionState) => void;
    const setRoles = vi.fn(() => new Promise<SessionState>((resolve) => { finish = resolve; }));
    const three = session({
      ...needsColumns,
      columns: [...needsColumns.columns, column({ index: 3, header: "IVA", role: null, decided_by: null, samples: ["21"] })],
    });
    await start(api(three, { setRoles }));
    await userEvent.click((await screen.findAllByRole("button", { name: "⊘ Ignore" }))[0]);
    await userEvent.click(pauseButton()!);
    const table = screen.getByRole("table", { name: "" });
    for (const control of [...within(table).getAllByRole("button"), ...within(table).getAllByRole("combobox")]) expect(control).toBeDisabled();
    finish(asking);
    expect(await home()).toBeInTheDocument();
  });

  it("says the import stays on Home when starting over", async () => {
    await start(api(asking));
    await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" });
    await userEvent.click(within(screen.getByRole("navigation", { name: /^Step \d of 3$/ })).getByRole("button", { name: "Choose file" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("It stays on Home, under Unfinished imports.");
    expect(dialog).not.toHaveTextContent("Files not processed yet");
  });
});
