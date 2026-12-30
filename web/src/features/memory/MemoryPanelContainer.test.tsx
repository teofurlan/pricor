import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, type MemoryApiClient } from "../../shared/api/client";
import type { Memory } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { I18nProvider } from "../../shared/i18n";
import { MemoryPanelContainer } from "./MemoryPanelContainer";

const memory: Memory = {
  id: "m1",
  text: "Prices include VAT",
  supplier_name: "Acme",
  source: "user_note",
  created_at: "2026-10-18T10:00:00Z",
  updated_at: "2026-10-18T10:00:00Z",
};

function fakeApi(overrides: Partial<MemoryApiClient> = {}): MemoryApiClient {
  return {
    listMemories: vi.fn().mockResolvedValue([memory]),
    createMemoryNote: vi.fn().mockResolvedValue({ ...memory, id: "m2", text: "USD" }),
    rememberSuggestion: vi.fn(),
    editMemory: vi.fn().mockResolvedValue({ ...memory, text: "Prices exclude VAT" }),
    deleteMemory: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

describe("MemoryPanelContainer", () => {
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("opens as a non-modal side panel, closes with Escape and restores the opener's focus", async () => {
    const onClose = vi.fn();
    const api = fakeApi();
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open onClose={onClose} />);
    const panel = await screen.findByRole("complementary", { name: "Saved notes & rules" });
    expect(screen.getByRole("button", { name: "Close notes" })).toHaveFocus();
    fireEvent.keyDown(panel, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();
    rerender(<I18nProvider><MemoryPanelContainer api={api} open={false} onClose={onClose} /></I18nProvider>);
    expect(opener).toHaveFocus();
    opener.remove();
  });
  it("slides out along its entry path before it is removed, and cannot be used meanwhile", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    vi.useFakeTimers();
    const api = fakeApi();
    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    expect(screen.getByRole("complementary", { name: "Saved notes & rules" })).not.toHaveClass("memory-drawer--closing");
    rerender(<MemoryPanelContainer api={api} open={false} onClose={vi.fn()} />);
    const closing = document.querySelector(".memory-drawer");
    expect(closing).toHaveClass("memory-drawer--closing");
    expect(closing).toHaveAttribute("inert");
    act(() => vi.advanceTimersByTime(260));
    expect(document.querySelector(".memory-drawer")).toBeNull();
  });

  it("is removed at once under reduced motion", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    const api = fakeApi();
    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    rerender(<MemoryPanelContainer api={api} open={false} onClose={vi.fn()} />);
    expect(document.querySelector(".memory-drawer")).toBeNull();
  });

  it("loads once and keeps add, edit and delete changes in the list", async () => {
    const api = fakeApi();
    const onMemoriesChange = vi.fn();
    renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} onMemoriesChange={onMemoriesChange} />);

    expect(await screen.findByText("Prices include VAT")).toBeInTheDocument();
    expect(api.listMemories).toHaveBeenCalledTimes(1);
    await userEvent.type(screen.getByLabelText("Note"), "USD");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(await screen.findByText("USD")).toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    const editor = screen.getByLabelText("Note text");
    await userEvent.clear(editor);
    await userEvent.type(editor, "Prices exclude VAT");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Prices exclude VAT")).toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    await userEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    await waitFor(() => expect(screen.queryByText("Prices exclude VAT")).toBeNull());
    expect(onMemoriesChange).toHaveBeenCalled();
  });

  it("reassures the user in plain language after a 503", async () => {
    const api = fakeApi({
      listMemories: vi.fn().mockRejectedValue(new ApiError(503, "memory_unavailable", "embedder unavailable")),
    });
    renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Saved notes are temporarily unavailable.");
  });

  it("clears loading if closed mid-citation refresh so reopening normally shows existing notes", async () => {
    let resolveRefresh!: (items: Memory[]) => void;
    const api = fakeApi({
      listMemories: vi
        .fn()
        .mockResolvedValueOnce([memory])
        .mockImplementationOnce(() => new Promise<Memory[]>((resolve) => { resolveRefresh = resolve; })),
    });

    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open={false} onClose={vi.fn()} />);
    await waitFor(() => expect(api.listMemories).toHaveBeenCalledTimes(1));

    // Open with a missing citation ID to start a refresh, then close before it completes.
    rerender(<MemoryPanelContainer api={api} open highlightedId="m-missing" onClose={vi.fn()} />);
    await waitFor(() => expect(api.listMemories).toHaveBeenCalledTimes(2));

    rerender(<MemoryPanelContainer api={api} open={false} highlightedId={null} onClose={vi.fn()} />);
    // Reopen normally from sidebar (highlightedId=null): existing notes must be visible, not stuck loading.
    rerender(<MemoryPanelContainer api={api} open highlightedId={null} onClose={vi.fn()} />);
    expect(await screen.findByText("Prices include VAT")).toBeInTheDocument();

    // Late refresh resolves after cancellation -> must be ignored without breaking state.
    resolveRefresh([]);
    await waitFor(() => expect(screen.getByText("Prices include VAT")).toBeInTheDocument());
  });

  it("reconciles existing notes and clears loading when adding a note during initial load", async () => {
    let resolveInitial!: (items: Memory[]) => void;
    const createdNote: Memory = { ...memory, id: "m2", text: "New note" };
    const api = fakeApi({
      listMemories: vi
        .fn()
        .mockImplementationOnce(() => new Promise<Memory[]>((resolve) => { resolveInitial = resolve; }))
        .mockResolvedValueOnce([memory, createdNote]),
      createMemoryNote: vi.fn().mockResolvedValue(createdNote),
    });

    renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Note"), "New note");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));

    expect(await screen.findByText("Prices include VAT")).toBeInTheDocument();
    expect(screen.getByText("New note")).toBeInTheDocument();

    // Even if initial request resolves late, it cannot overwrite the reconciled list.
    resolveInitial([]);
    await waitFor(() => expect(screen.getByText("New note")).toBeInTheDocument());
  });

  it("clears loading if adding a note fails while initial load is still pending", async () => {
    const api = fakeApi({
      listMemories: vi.fn().mockImplementation(() => new Promise<Memory[]>(() => {})),
      createMemoryNote: vi.fn().mockRejectedValue(new ApiError(503, "memory_unavailable", "down")),
    });

    renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    await userEvent.type(screen.getByLabelText("Note"), "Broken note");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Saved notes are temporarily unavailable.");
    expect(screen.queryByText(/Loading/)).toBeNull();
  });

  it("keeps a confirmed creation visible when a missing citation opens while creation is in flight", async () => {
    let resolveCreate!: (item: Memory) => void;
    const createdNote: Memory = { ...memory, id: "m2", text: "Created during citation" };
    const citedNote: Memory = { ...memory, id: "m-cited", text: "Cited from assistant" };
    const api = fakeApi({
      listMemories: vi
        .fn()
        .mockResolvedValueOnce([memory])
        .mockResolvedValueOnce([memory, createdNote, citedNote]),
      createMemoryNote: vi.fn().mockImplementation(
        () => new Promise<Memory>((resolve) => { resolveCreate = resolve; }),
      ),
    });

    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    expect(await screen.findByText("Prices include VAT")).toBeInTheDocument();

    // Start creating a note (in flight).
    await userEvent.type(screen.getByLabelText("Note"), "Created during citation");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(api.createMemoryNote).toHaveBeenCalledTimes(1);

    // While creation is pending, a missing citation opens Notes: must defer refresh until creation settles.
    rerender(<MemoryPanelContainer api={api} open highlightedId="m-cited" onClose={vi.fn()} />);
    expect(api.listMemories).toHaveBeenCalledTimes(1);

    // Confirm creation: both the newly created note and the cited note must be visible.
    resolveCreate(createdNote);
    expect(await screen.findByText("Created during citation")).toBeInTheDocument();
    expect(await screen.findByText("Cited from assistant")).toBeInTheDocument();
    expect(api.listMemories).toHaveBeenCalledTimes(2);
  });

  it("runs a deferred citation refresh even if the in-flight write fails while keeping the write error", async () => {
    let rejectCreate!: (reason: unknown) => void;
    const citedNote: Memory = { ...memory, id: "m-cited", text: "Cited after failed write" };
    const api = fakeApi({
      listMemories: vi
        .fn()
        .mockResolvedValueOnce([memory])
        .mockResolvedValueOnce([memory, citedNote]),
      createMemoryNote: vi.fn().mockImplementation(
        () => new Promise<Memory>((_resolve, reject) => { rejectCreate = reject; }),
      ),
    });

    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open onClose={vi.fn()} />);
    expect(await screen.findByText("Prices include VAT")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Note"), "Will fail");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));

    rerender(<MemoryPanelContainer api={api} open highlightedId="m-cited" onClose={vi.fn()} />);
    expect(api.listMemories).toHaveBeenCalledTimes(1);

    rejectCreate(new ApiError(503, "memory_unavailable", "down"));
    expect(await screen.findByText("Cited after failed write")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Saved notes are temporarily unavailable.");
    expect(api.listMemories).toHaveBeenCalledTimes(2);
  });

  it("reloads notes on ordinary reopen if a cancelled citation refresh superseded an unfinished initial load", async () => {
    const api = fakeApi({
      listMemories: vi
        .fn()
        .mockImplementationOnce(() => new Promise<Memory[]>(() => {}))
        .mockImplementationOnce(() => new Promise<Memory[]>(() => {}))
        .mockResolvedValueOnce([memory]),
    });

    const { rerender } = renderWithI18n(<MemoryPanelContainer api={api} open={false} onClose={vi.fn()} />);
    // Supersede initial load with a missing citation refresh, then close before either completes.
    rerender(<MemoryPanelContainer api={api} open highlightedId="m-missing" onClose={vi.fn()} />);
    rerender(<MemoryPanelContainer api={api} open={false} highlightedId={null} onClose={vi.fn()} />);

    // Reopening normally must recover by loading the list rather than staying empty.
    rerender(<MemoryPanelContainer api={api} open highlightedId={null} onClose={vi.fn()} />);
    expect(await screen.findByText("Prices include VAT")).toBeInTheDocument();
  });

  it("closes only the supplier list on the first Escape, then closes the drawer on the next Escape", async () => {
    const onClose = vi.fn();
    const api = fakeApi();
    renderWithI18n(
      <MemoryPanelContainer
        api={api}
        open
        onClose={onClose}
        savedSuppliers={["Ferretería Norte", "Mayorista Sur"]}
      />,
    );
    await screen.findByText("Prices include VAT");

    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    const supplier = screen.getByLabelText("Supplier");
    await userEvent.click(supplier);
    expect(screen.getByRole("listbox", { name: "Saved suppliers" })).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();

    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("keeps the supplier list closed after submitting a new supplier name with Enter", async () => {
    const api = fakeApi({
      createMemoryNote: vi.fn().mockResolvedValue({
        ...memory,
        id: "m-new",
        text: "Always USD",
        supplier_name: "Proveedor Nuevo",
      }),
    });
    renderWithI18n(
      <MemoryPanelContainer
        api={api}
        open
        onClose={vi.fn()}
        savedSuppliers={["Ferretería Norte", "Mayorista Sur"]}
      />,
    );
    await screen.findByText("Prices include VAT");

    await userEvent.type(screen.getByLabelText("Note"), "Always USD");
    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    await userEvent.type(screen.getByLabelText("Supplier"), "Proveedor Nuevo{Enter}");

    expect(await screen.findByText("Always USD")).toBeInTheDocument();
    expect(api.createMemoryNote).toHaveBeenCalledWith("Always USD", "Proveedor Nuevo");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });
});
