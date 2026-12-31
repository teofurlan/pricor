import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type MemoryApiClient, type SuppliersApiClient } from "../shared/api/client";
import type { Memory, SessionState } from "../shared/api/types";
import { previewPage, question, session } from "../test/fixtures";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const memory: Memory = {
  id: "m1",
  text: "Prices include VAT",
  supplier_name: "Acme",
  source: "user_note",
  created_at: "2026-10-18T10:00:00Z",
  updated_at: "2026-10-18T10:00:00Z",
};

function fakeApi(overrides: Partial<ApiClient & MemoryApiClient> = {}): ApiClient & MemoryApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn(unexpected("createImport")), getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")), setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")), setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")), preview: vi.fn().mockResolvedValue(previewPage()),
    approve: vi.fn(unexpected("approve")), report: vi.fn(unexpected("report")),
    listSheets: vi.fn().mockResolvedValue([]), getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    exportUrl: () => "", rejectedUrl: () => "", reportUrl: () => "",
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
    listMemories: vi.fn().mockResolvedValue([memory]), createMemoryNote: vi.fn(unexpected("createMemoryNote")),
    rememberSuggestion: vi.fn().mockResolvedValue(memory), editMemory: vi.fn(unexpected("editMemory")),
    deleteMemory: vi.fn(unexpected("deleteMemory")),
    ...overrides,
  };
}

async function startImport() {
  await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a,b"], "list.csv"));
  await userEvent.clear(screen.getByLabelText("Supplier for list.csv"));
  await userEvent.type(screen.getByLabelText("Supplier for list.csv"), "Acme");
  await userEvent.click(screen.getByRole("button", { name: "Start import" }));
}

const suggested = question({
  suggestion: { suggested_by: "model", option: "USD", confidence: 0.6, calibrated: false, evidence: [], memory_ids: ["m1", "gone"] },
});
const asking = session({ questions: [suggested] });

describe("ImportWizard memory", () => {
  it("loads memories once and displays suggestion citations including deleted ids", async () => {
    const api = fakeApi({ createImport: vi.fn().mockResolvedValue(asking) });
    renderWithI18n(<AppShell api={api} />);
    await startImport();
    expect(await screen.findByText("Based on your saved notes:")).toBeInTheDocument();
    expect(screen.getByText("Prices include VAT")).toBeInTheDocument();
    expect(screen.getByText("a note that was deleted")).toBeInTheDocument();
    expect(api.listMemories).toHaveBeenCalledTimes(1);
  });

  it("remembers only an accepted model suggestion after the question leaves the server session", async () => {
    const accepted: SessionState = session({ status: "ready_for_preview", answers: { currency: "USD" }, questions: [] });
    const api = fakeApi({ createImport: vi.fn().mockResolvedValue(asking), answer: vi.fn().mockResolvedValue(accepted) });
    renderWithI18n(<AppShell api={api} />);
    await startImport();
    await userEvent.click(screen.getByRole("button", { name: /US dollars/ }));
    await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" });
    await userEvent.click(screen.getByRole("button", { name: /Answer questions/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Save as a note" }));
    expect(api.rememberSuggestion).toHaveBeenCalledWith("s1", "currency");
    expect(await screen.findByText("Saved to notes")).toBeInTheDocument();
  });

  it("does not offer Save as a note when the user rejected the suggestion", async () => {
    const rejected = session({ status: "ready_for_preview", answers: { currency: "ARS" }, questions: [] });
    const api = fakeApi({ createImport: vi.fn().mockResolvedValue(asking), answer: vi.fn().mockResolvedValue(rejected) });
    renderWithI18n(<AppShell api={api} />);
    await startImport();
    await userEvent.click(screen.getByRole("button", { name: /Argentine pesos/ }));
    await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" });
    await userEvent.click(screen.getByRole("button", { name: /Answer questions/ }));
    const history = await screen.findByRole("list", { name: "Answered questions" });
    expect(within(history).getByText("Argentine pesos (ARS)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save as a note" })).toBeNull();
  });

  it("shows the server message when remembering is rejected", async () => {
    const accepted = session({ status: "ready_for_preview", answers: { currency: "USD" }, questions: [] });
    const api = fakeApi({
      createImport: vi.fn().mockResolvedValue(asking),
      answer: vi.fn().mockResolvedValue(accepted),
      rememberSuggestion: vi.fn().mockRejectedValue(new ApiError(409, "suggestion_not_accepted", "The recorded answer is not the suggestion.")),
    });
    renderWithI18n(<AppShell api={api} />);
    await startImport();
    await userEvent.click(screen.getByRole("button", { name: /US dollars/ }));
    await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" });
    await userEvent.click(screen.getByRole("button", { name: /Answer questions/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Save as a note" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The recorded answer is not the suggestion.");
  });

  it("quotes the note on a suggestion that cites it", async () => {
    const citing = question({
      suggestion: { suggested_by: "model", option: "USD", confidence: 0.6, calibrated: false, evidence: [], memory_ids: [], cites_note: true },
    });
    const api = fakeApi({ createImport: vi.fn().mockResolvedValue(session({ note: "Prices are in dollars", questions: [citing] })) });
    renderWithI18n(<AppShell api={api} />);
    await startImport();
    expect(await screen.findByText("Based on your note:")).toBeInTheDocument();
    expect(screen.getByText("Prices are in dollars")).toBeInTheDocument();
  });

  it("offers saved suppliers in the notes drawer and submits the picked name", async () => {
    const created: Memory = { ...memory, id: "m2", text: "Always USD", supplier_name: "Ferretería Norte" };
    const api: ApiClient & MemoryApiClient & SuppliersApiClient = {
      ...fakeApi({ createMemoryNote: vi.fn().mockResolvedValue(created) }),
      listSuppliers: vi.fn().mockResolvedValue(["Ferretería Norte", "Mayorista Sur"]),
    };
    renderWithI18n(<AppShell api={api} />);

    await userEvent.click(screen.getByRole("button", { name: /^Notes/ }));
    await screen.findByText("Prices include VAT");

    await userEvent.type(screen.getByLabelText("Note"), "Always USD");
    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    await userEvent.click(screen.getByLabelText("Supplier"));
    await userEvent.click(await screen.findByRole("option", { name: "Ferretería Norte" }));
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));

    expect(api.createMemoryNote).toHaveBeenCalledWith("Always USD", "Ferretería Norte");
  });

  describe("saving the note at approval", () => {
    const ready = session({ status: "ready_for_preview", note: "Prices are in dollars", questions: [] });
    const signed = { ...ready, status: "approved" as const, approved: true };

    async function sign(api: ApiClient & MemoryApiClient) {
      renderWithI18n(<AppShell api={api} />);
      await startImport();
      await userEvent.click(await screen.findByRole("button", { name: "Approve and save" }));
      await screen.findByRole("heading", { level: 1, name: "Approved. The new costs are saved." });
    }

    it("offers it once, saves it for the supplier, then shows it saved", async () => {
      const saved: Memory = { ...memory, id: "m2", text: "Prices are in dollars" };
      const api = fakeApi({
        createImport: vi.fn().mockResolvedValue(ready),
        approve: vi.fn().mockResolvedValue(signed),
        createMemoryNote: vi.fn().mockResolvedValue(saved),
      });
      await sign(api);
      await userEvent.click(screen.getByRole("button", { name: "Save this note for Ferreteria Ejemplo" }));
      expect(await screen.findByText("Saved to notes")).toBeInTheDocument();
      expect(api.createMemoryNote).toHaveBeenCalledTimes(1);
      expect(api.createMemoryNote).toHaveBeenCalledWith("Prices are in dollars", "Ferreteria Ejemplo");
      expect(screen.queryByRole("button", { name: /Save this note/ })).toBeNull();
    });

    it("shows the server message when saving fails, and lets the user try again", async () => {
      const api = fakeApi({
        createImport: vi.fn().mockResolvedValue(ready),
        approve: vi.fn().mockResolvedValue(signed),
        createMemoryNote: vi.fn().mockRejectedValue(new ApiError(422, "invalid_memory", "The note is not valid.")),
      });
      await sign(api);
      await userEvent.click(screen.getByRole("button", { name: /Save this note/ }));
      expect(await screen.findByRole("alert")).toHaveTextContent("The note is not valid.");
      expect(screen.getByRole("button", { name: /Save this note/ })).toBeInTheDocument();
    });

    it("is not offered when the import had no note", async () => {
      const api = fakeApi({
        createImport: vi.fn().mockResolvedValue({ ...ready, note: null }),
        approve: vi.fn().mockResolvedValue({ ...signed, note: null }),
      });
      await sign(api);
      expect(screen.queryByRole("button", { name: /Save this note/ })).toBeNull();
    });
  });
});
