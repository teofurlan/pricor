import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../../shared/api/client";
import type { SessionState } from "../../shared/api/types";
import { change, previewPage, question, session } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { ImportWizard } from "./ImportWizard";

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
    config: vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false }),
    ...overrides,
  };
}

async function startImport() {
  await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a,b"], "lista.csv"));
  await userEvent.clear(screen.getByLabelText("Supplier for lista.csv"));
  await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Ferreteria Ejemplo");
  await userEvent.click(screen.getByRole("button", { name: "Start import" }));
}

const asking = session({ status: "questions_pending", questions: [question()] });
const progress = (position: number) => screen.getByRole("navigation", { name: `Step ${position} of 3` });

describe("ImportWizard simplified load flow", () => {
  it("shows three stages and marks the right one as current", async () => {
    const api = fakeApi({
      createImport: vi.fn().mockResolvedValue(asking),
      answer: vi.fn().mockResolvedValue(session({ status: "ready_for_preview", questions: [question()], answers: { currency: "ARS" } })),
    });
    renderWithI18n(<ImportWizard api={api} />);
    await screen.findByLabelText("Price list file");
    expect(within(progress(1)).getAllByRole("listitem").map((item) => item.textContent?.replace(/^(✓|\d+)/, ""))).toEqual([
      "Choose file",
      "Answer questions",
      "Review and sign",
    ]);
    expect(within(progress(1)).getByText("Choose file").closest("li")).toHaveAttribute("aria-current", "step");

    await startImport();
    await screen.findByRole("button", { name: /Argentine pesos/ });
    expect(within(progress(2)).getByText("Answer questions").closest("li")).toHaveAttribute("aria-current", "step");
    expect(within(progress(2)).getByRole("button", { name: "Choose file" })).toBeEnabled();

    await userEvent.click(screen.getByRole("button", { name: /Argentine pesos/ }));
    await screen.findByRole("heading", { level: 1, name: "Everything is ready to sign" });
    expect(within(progress(3)).getByText("Review and sign").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("goes straight to the questions on a recognized list and says so", async () => {
    const reused: SessionState = { ...asking, mode: "reuse", based_on_plan_version: 2, changes: [] };
    renderWithI18n(<ImportWizard api={fakeApi({ createImport: vi.fn().mockResolvedValue(reused) })} />);
    await startImport();
    expect(await screen.findByRole("button", { name: /Argentine pesos/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm columns" })).toBeNull();
    expect(screen.getByText("We recognized this list. We read it the same way as the last one.")).toBeInTheDocument();
  });

  it("includes the previous approval date in the recognized banner when based_on_approved_at is present", async () => {
    const reused: SessionState = {
      ...asking,
      mode: "reuse",
      based_on_plan_version: 2,
      based_on_approved_at: "2026-10-25T12:00:00Z",
      changes: [],
    };
    renderWithI18n(<ImportWizard api={fakeApi({ createImport: vi.fn().mockResolvedValue(reused) })} />, "es");
    await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Ferreteria Ejemplo");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));
    expect(await screen.findByText("Reconocimos esta lista. La leímos igual que la del 25/10/2026.")).toBeInTheDocument();
  });

  it("still shows the columns when the recognized list has moved or new columns", async () => {
    const reused: SessionState = { ...asking, mode: "reuse", based_on_plan_version: 2, changes: [change({ kind: "new", header: "Rubro" })] };
    renderWithI18n(<ImportWizard api={fakeApi({ createImport: vi.fn().mockResolvedValue(reused) })} />);
    await startImport();
    expect(await screen.findByRole("button", { name: "Confirm columns" })).toBeInTheDocument();
    expect(screen.getByText("We recognized this list. We read it the same way as the last one.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /Reusing plan v2/ })).toBeInTheDocument();
  });

  it("shows the columns when the roles need the user's confirmation", async () => {
    const needsRoles = session({ status: "role_confirmation_required", role_issues: ["price"] });
    renderWithI18n(<ImportWizard api={fakeApi({ createImport: vi.fn().mockResolvedValue(needsRoles) })} />);
    await startImport();
    expect(await screen.findByRole("button", { name: "Confirm columns" })).toBeInTheDocument();
    expect(within(progress(2)).getByText("Answer questions").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("keeps the columns hidden until the user asks for the detail", async () => {
    renderWithI18n(<ImportWizard api={fakeApi({ createImport: vi.fn().mockResolvedValue(asking) })} />);
    await startImport();
    await screen.findByRole("button", { name: /Argentine pesos/ });
    expect(screen.queryByRole("button", { name: "Confirm columns" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "See detail" }));
    expect(await screen.findByRole("button", { name: "Confirm columns" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm columns" }));
    expect(await screen.findByRole("button", { name: /Argentine pesos/ })).toBeInTheDocument();
  });

  it("shows Saved only once the server holds the answer", async () => {
    let finish!: (value: SessionState) => void;
    const answered = session({ status: "questions_pending", questions: [question(), question({ id: "vat" })], answers: { currency: "ARS" } });
    const api = fakeApi({
      createImport: vi.fn().mockResolvedValue(session({ status: "questions_pending", questions: [question(), question({ id: "vat" })] })),
      answer: vi.fn(() => new Promise<SessionState>((resolve) => { finish = resolve; })),
    });
    renderWithI18n(<ImportWizard api={api} />);
    await startImport();
    expect(screen.queryByText("Saved")).toBeNull();
    await userEvent.click(await screen.findAllByRole("button", { name: /Argentine pesos/ }).then((items) => items[0]));
    expect(screen.queryByText("Saved")).toBeNull();
    finish(answered);
    expect(await screen.findByText("Saved")).toBeInTheDocument();
  });
});
