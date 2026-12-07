import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../../shared/api/client";
import { previewPage, session } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { ImportWizard } from "./ImportWizard";

const rejection = () =>
  new ApiError(422, "not_a_price_list", "the file does not look like a price list", { verdict: "not_price_list", reasons: ["no_prices", "no_codes"] });

function fakeApi(createImport: ApiClient["createImport"]): ApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport,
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
  };
}

describe("a file that does not look like a price list", () => {
  it("explains what was detected and resends the same file and options with continue_anyway", async () => {
    const createImport = vi.fn()
      .mockRejectedValueOnce(rejection())
      .mockResolvedValue(session({ id: "s1", supplier_name: "Ferreteria", status: "ready_for_preview", answers: { currency: "ARS" } }));
    renderWithI18n(<ImportWizard api={fakeApi(createImport)} />, "es");

    const file = new File(["a"], "Ferreteria_lista.csv");
    await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), file);
    await userEvent.click(screen.getByRole("button", { name: /^Iniciar/ }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Este archivo no parece una lista de precios");
    expect(alert).toHaveTextContent("No encontramos precios ni códigos.");
    expect(alert).toHaveTextContent("Ferreteria_lista.csv");
    await waitFor(() => expect(alert).toHaveFocus());
    // The file stays chosen in the form.
    expect(screen.getAllByText("Ferreteria_lista.csv").length).toBeGreaterThan(0);

    await userEvent.click(screen.getByRole("button", { name: "Es una lista de precios, seguir igual" }));

    await waitFor(() => expect(createImport).toHaveBeenCalledTimes(2));
    const [first, second] = createImport.mock.calls.map(([input]) => input);
    expect(first.continueAnyway).toBeUndefined();
    expect(second).toEqual({ ...first, continueAnyway: true });
    expect(second.file).toBe(file);
  });

  it("keeps the plain error banner for other failures", async () => {
    const createImport = vi.fn().mockRejectedValue(new ApiError(422, "unreadable_file", "x"));
    renderWithI18n(<ImportWizard api={fakeApi(createImport)} />, "es");
    await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), new File(["a"], "Ferreteria_lista.csv"));
    await userEvent.click(screen.getByRole("button", { name: /^Iniciar/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No se pudo leer el archivo");
    expect(screen.queryByRole("button", { name: /seguir igual/ })).toBeNull();
  });
});
