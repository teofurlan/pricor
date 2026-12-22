import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../../shared/api/client";
import type { ImportProgressStage, SessionState } from "../../shared/api/types";
import { previewPage, question, session } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { AppShell } from "../../app/AppShell";

function fakeApi(overrides: Partial<ApiClient> = {}): ApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn(unexpected("createImport")),
    getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")),
    setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")),
    setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")),
    preview: vi.fn().mockResolvedValue(previewPage()),
    approve: vi.fn(unexpected("approve")),
    listSheets: vi.fn().mockResolvedValue([]),
    getSample: vi.fn().mockResolvedValue({ header: [], rows: [] }),
    exportSheet: vi.fn().mockResolvedValue({ header: [], rows: [], total: 0 }),
    askQuestion: vi.fn().mockResolvedValue({ reply: "", suggested_option: null }),
    report: vi.fn(() => Promise.reject(new ApiError(409, "no_previous_import", "nothing to compare with"))),
    exportUrl: (id, format) => `/imports/${id}/export?format=${format}`,
    rejectedUrl: (id, format) => `/imports/${id}/rejected?format=${format}`,
    reportUrl: (id) => `/imports/${id}/report/export?format=csv`,
    config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: false }),
    ...overrides,
  };
}

describe("ImportFlow live stage progress", () => {
  it("advances the four-stage progress indicator as events arrive", async () => {
    let emitStage!: (stage: ImportProgressStage) => void;
    let finish!: (value: SessionState) => void;

    const api = fakeApi({
      createImportWithProgress: vi.fn(
        (_input, onStage) =>
          new Promise<SessionState>((resolve) => {
            emitStage = onStage;
            finish = resolve;
          }),
      ),
    });

    renderWithI18n(<AppShell api={api} />);
    await userEvent.upload(await screen.findByLabelText("Price list file"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Supplier for lista.csv"));
    await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Bulonera Camba");
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));

    act(() => emitStage("reading"));
    const list = await screen.findByRole("list", { name: "Import progress" });
    const status = list.closest('[role="status"]') as HTMLElement;
    expect(within(status).getByText("Reading the file…")).toBeInTheDocument();
    expect(within(list).getByText("File").closest("li")).toHaveAttribute("aria-current", "step");

    act(() => emitStage("classifying"));
    expect(within(status).getByText("Identifying columns…")).toBeInTheDocument();
    expect(within(list).getByText("File").closest("li")).toHaveAttribute("data-state", "done");
    expect(within(list).getByText("Columns").closest("li")).toHaveAttribute("data-state", "done");
    expect(within(list).getByText("Roles").closest("li")).toHaveAttribute("aria-current", "step");
    expect(within(list).getByText("Plan").closest("li")).toHaveAttribute("data-state", "pending");

    await act(async () => {
      finish(session({ status: "questions_pending", questions: [question()] }));
    });
    expect(screen.queryByRole("list", { name: "Import progress" })).not.toBeInTheDocument();
  });
});
