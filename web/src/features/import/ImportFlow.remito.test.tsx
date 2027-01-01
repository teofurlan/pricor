import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../../shared/api/client";
import type { Activity, SessionState } from "../../shared/api/types";
import { previewPage, priceReport, question, reportChange, session } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { AppShell } from "../../app/AppShell";

function fakeApi(overrides: Partial<ApiClient> = {}): ApiClient {
  const unexpected = (name: string) => () => Promise.reject(new Error(`unexpected call: ${name}`));
  return {
    createImport: vi.fn().mockResolvedValue(ready),
    getImport: vi.fn(unexpected("getImport")),
    chooseHeader: vi.fn(unexpected("chooseHeader")),
    setRoles: vi.fn(unexpected("setRoles")),
    answer: vi.fn(unexpected("answer")),
    setManualRate: vi.fn(unexpected("setManualRate")),
    refreshRate: vi.fn(unexpected("refreshRate")),
    preview: vi.fn().mockResolvedValue(previewPage()),
    approve: vi.fn().mockResolvedValue(approved),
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

const ready: SessionState = session({
  status: "ready_for_preview",
  questions: [question()],
  answers: { currency: "ARS" },
});
const approved: SessionState = { ...ready, status: "approved", approved: true };

async function startImport() {
  await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a,b"], "lista.csv"));
  await userEvent.clear(screen.getByLabelText("Supplier for lista.csv"));
  await userEvent.type(screen.getByLabelText("Supplier for lista.csv"), "Ferreteria Ejemplo");
  await userEvent.click(screen.getByRole("button", { name: "Start import" }));
}

const activityWith = (suppliers: Activity["suppliers"]): Activity => ({ imports: [], suppliers });
const withActivity = (activity: Activity) => ({ activity: vi.fn().mockResolvedValue(activity) });

async function toRemito(api: ApiClient) {
  renderWithI18n(<AppShell api={api} />);
  if (api.activity) await userEvent.click(await screen.findByRole("button", { name: /Load a new list/ }));
  await startImport();
  await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" });
}

describe("ImportWizard remito", () => {
  it("says before approving that the list changes the cheapest supplier, and in the report after it", async () => {
    const cheapestChanges = vi.fn().mockResolvedValue({
      exchange_rate: null,
      changes: [{
        import_id: "s1", supplier: "Beta", listed_at: "2026-12-30T15:00:00Z", previous_cheapest: ["Alfa"], lost: null,
        product: { id: "p1", name: "Cinta aisladora", currency: "ARS", unit: "piece", cheapest: ["Beta"], tie: false, saving_percent: null, suppliers: [] },
      }],
    });
    await toRemito(fakeApi({ cheapestChanges }));

    const title = "This list changes the cheapest supplier";
    expect(await screen.findByRole("region", { name: title })).toHaveTextContent("The cheapest is now Beta.");
    await userEvent.click(screen.getByRole("button", { name: "Approve and save" }));
    await userEvent.click(await screen.findByRole("tab", { name: "Price changes" }));
    expect(await screen.findByRole("region", { name: title })).toBeInTheDocument();
  });

  it("opens stage 3 on a summary of the list with pre-sign price changes, not on the row table", async () => {
    const api = fakeApi({
      report: vi.fn().mockResolvedValue(priceReport({
        summary: { ...priceReport().summary, increases: 2, decreases: 4, new_products: 2, discontinued: 1, anomalies: 3, median_change_pct: "4.20" },
        increases: [reportChange({ change_pct: "10.00" }), reportChange({ change_pct: "5.00" })],
      })),
    });
    await toRemito(api);

    expect(screen.getByText("Ferreteria Ejemplo · lista.csv")).toBeInTheDocument();
    expect(await screen.findByRole("group", { name: "Ready to use" })).toHaveTextContent("5");
    const review = screen.getByRole("group", { name: "To review" });
    expect(review).toHaveTextContent("1");
    expect(review).toHaveTextContent("not exported yet");
    expect(screen.queryByRole("table")).toBeNull();
    expect(api.report).toHaveBeenCalledWith("s1");

    const up = await screen.findByRole("group", { name: /Went up/ });
    expect(up).toHaveTextContent("2");
    expect(up).toHaveTextContent("avg. +7.5 %");
    expect(screen.getByText("What changed since 01/10/2026")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Median change/ })).toBeNull();
    expect(screen.queryByRole("group", { name: /Anomalies to review/ })).toBeNull();
    const changed = screen.getByRole("list", { name: "What changed since 01/10/2026" });
    expect(changed).toHaveTextContent("Went down4");
    expect(changed).toHaveTextContent("New2");
    expect(changed).toHaveTextContent("No longer on the list1");
    expect(screen.getByRole("button", { name: "Approve and save" })).toBeInTheDocument();
  });

  it("shows the file to be downloaded before signing", async () => {
    const outputPreview = vi.fn().mockResolvedValue({ header: ["SKU", "Costo"], rows: [["00123", "1000.00"]], total: 5 });
    await toRemito(fakeApi({ outputPreview }));

    const table = await screen.findByRole("table", { name: "Your file will look like this" });
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(["SKU", "Costo"]);
    expect(outputPreview).toHaveBeenCalledWith("s1", 5);
  });

  it("waits for the columns to be saved or cancelled before signing", async () => {
    const columns = [{ field: "supplier_code", name: "supplier_code", standard_name: "supplier_code", visible: true }];
    const outputPreview = vi.fn().mockResolvedValue({ header: ["supplier_code"], rows: [["00123"]], total: 5, columns });
    const standardColumns = { getStandardColumns: vi.fn(), chooseStandardColumns: vi.fn(), resetStandardColumns: vi.fn() };
    await toRemito(fakeApi({ outputPreview, ...standardColumns }));

    await userEvent.click(await screen.findByRole("button", { name: "Choose columns" }));
    expect(screen.getByRole("button", { name: "Approve and save" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Approve and save" })).toBeEnabled();
  });

  it("lists what was taken as true, one line per answered question", async () => {
    await toRemito(fakeApi());

    const list = screen.getByRole("list", { name: "What we took as true" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(1);
    expect(list).toHaveTextContent("Argentine pesos (ARS)");
    expect(list).toHaveTextContent("Which currency are the prices in?");
    expect(within(list).getByRole("button", { name: "Change: Argentine pesos (ARS)" })).toBeInTheDocument();
  });

  it("lists the answers reused from the supplier's previous list, and lets the user change them", async () => {
    const map = 'map:{"$":"ARS","u$s":"USD"}';
    const currency = question();
    const vat = question({
      id: "price_includes_vat",
      text: { en: "Do the prices include VAT?", es: "¿Los precios incluyen IVA?" },
      options: [
        { token: "yes", label: { en: "Yes, VAT is included", es: "Sí, incluyen IVA" } },
        { token: "no", label: { en: "No, without VAT", es: "No, sin IVA" } },
      ],
    });
    const reused = session({
      status: "ready_for_preview",
      mode: "reuse",
      based_on_plan_version: 1,
      questions: [],
      answers: { price_includes_vat: "no", currency: map },
      answered_questions: [
        vat,
        { ...currency, options: [{ token: map, label: { en: 'Detected: "$" → ARS, "u$s" → USD', es: 'Detectado: "$" → ARS, "u$s" → USD' } }, ...currency.options] },
      ],
      reused_answers: ["price_includes_vat", "currency"],
    });
    const answer = vi.fn().mockResolvedValue({
      ...reused, answers: { ...reused.answers, price_includes_vat: "yes" }, reused_answers: ["currency"],
    });
    await toRemito(fakeApi({ createImport: vi.fn().mockResolvedValue(reused), answer }));

    const rows = () => within(screen.getByRole("list", { name: "What we took as true" })).getAllByRole("listitem");
    expect(rows()).toHaveLength(2);
    expect(rows()[0]).toHaveTextContent("No, without VATDo the prices include VAT?From the previous list");
    expect(rows()[1]).toHaveTextContent('Detected: "$" → ARS, "u$s" → USD');
    expect(rows()[1]).toHaveTextContent("From the previous list");
    expect(rows()[1]).not.toHaveTextContent("map:");

    await userEvent.click(screen.getByRole("button", { name: "Change: No, without VAT" }));
    const group = await screen.findByRole("group", { name: "Do the prices include VAT?" });
    await userEvent.click(within(group).getByRole("button", { name: /Yes, VAT is included/ }));
    expect(answer).toHaveBeenCalledWith("s1", "price_includes_vat", "yes");

    await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" });
    expect(rows()[0]).toHaveTextContent("Yes, VAT is included");
    expect(rows()[0]).not.toHaveTextContent("From the previous list");
    expect(rows()[1]).toHaveTextContent("From the previous list");
  });

  it("holds back a currency that contradicts the file, and lists it for the approval once confirmed", async () => {
    const mismatch = { chosen: "ARS", rows: 40, total_rows: 304, found: ["USD"], confirmed: false };
    const asking = session({ questions: [question()] });
    const answer = vi.fn()
      .mockResolvedValueOnce({ ...asking, currency_mismatch: mismatch })
      .mockResolvedValueOnce({ ...ready, questions: [], currency_mismatch: { ...mismatch, confirmed: true } });
    renderWithI18n(<AppShell api={fakeApi({ createImport: vi.fn().mockResolvedValue(asking), answer })} />);
    await startImport();

    await userEvent.click(await screen.findByRole("button", { name: /Argentine pesos/ }));
    expect(await screen.findByRole("alert", { name: "Your answer does not match the file" })).toHaveTextContent("40 of 304 rows are in USD");
    expect(screen.getByRole("button", { name: /Argentine pesos/ })).toHaveAttribute("aria-pressed", "false");

    await userEvent.click(screen.getByRole("button", { name: "Save everything in ARS" }));
    expect(answer).toHaveBeenLastCalledWith("s1", "currency", "ARS", true);
    const assumed = await screen.findByRole("list", { name: "What we took as true" });
    expect(assumed).toHaveTextContent("In the file, 40 of 304 rows are in USD. They are saved in ARS with the same number, not converted.");
  });

  it("lists the exchange rate of the session as one of the assumptions", async () => {
    const converting = session({
      status: "ready_for_preview",
      questions: [question()],
      answers: { currency: "USD" },
      fx: { from: "USD", to: "ARS", rate_type: "oficial", side: "venta", error: null, snapshot: { rate: "1535", rate_type: "oficial", side: "venta", source: "dolarapi", quoted_at: "2026-10-14T10:00:00+00:00", date: "2026-10-14", stale: false } },
    });
    await toRemito(fakeApi({ createImport: vi.fn().mockResolvedValue(converting) }));

    const list = screen.getByRole("list", { name: "What we took as true" });
    expect(list).toHaveTextContent("Exchange rate: 1 USD = 1,535 ARS");
    expect(within(list).getAllByRole("button", { name: /^Change/ })).toHaveLength(2);
  });

  it("says plainly that a first list has nothing to compare with", async () => {
    await toRemito(fakeApi());

    expect(await screen.findByText("This is the first list from Ferreteria Ejemplo: there is no earlier list to compare with.")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Went up/ })).toBeNull();
    expect(screen.queryByText(/What changed since/)).toBeNull();
  });

  it("says nothing about earlier lists when the report is unavailable", async () => {
    const api = fakeApi({
      report: vi.fn(() => Promise.reject(new ApiError(409, "invalid_operation", "price history is disabled"))),
    });
    await toRemito(api);

    await waitFor(() => expect(api.report).toHaveBeenCalledWith("s1"));
    expect(screen.queryByText(/first list from/)).toBeNull();
    expect(screen.queryByText(/What changed since/)).toBeNull();
  });

  it("takes the user back to the question when they choose Change", async () => {
    const other = session({ status: "ready_for_preview", questions: [question()], answers: { currency: "USD" } });
    const api = fakeApi({ answer: vi.fn().mockResolvedValue(other) });
    await toRemito(api);

    await userEvent.click(screen.getByRole("button", { name: "Change: Argentine pesos (ARS)" }));
    const group = await screen.findByRole("group", { name: "Which currency are the prices in?" });
    expect(screen.queryByRole("button", { name: "Approve and save" })).toBeNull();

    await userEvent.click(within(group).getByRole("button", { name: /US dollars/ }));
    expect(api.answer).toHaveBeenCalledWith("s1", "currency", "USD");
    await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" });
    expect(screen.getByRole("list", { name: "What we took as true" })).toHaveTextContent("US dollars (USD)");
  });

  it("opens the row table and the rejected rows with Row by row, and comes back", async () => {
    await toRemito(fakeApi());

    await userEvent.click(screen.getByRole("button", { name: "See row by row" }));
    expect(await screen.findByLabelText("Accepted")).toHaveTextContent("5");
    expect(screen.getByRole("table")).toHaveTextContent("Tornillo");
    expect(screen.getByText(/cannot parse 'abc'/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Back to the summary" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Everything is ready to approve" })).toBeInTheDocument();
  });

  it("opens the rows to review straight from the number", async () => {
    await toRemito(fakeApi());

    await userEvent.click(screen.getByRole("button", { name: "See the 1 row to review" }));
    expect(await screen.findByText(/cannot parse 'abc'/)).toBeInTheDocument();
  });

  it("signs, shows what changed, the downloads, and goes back to Home", async () => {
    const api = fakeApi({
      ...withActivity(activityWith([{ supplier_name: "Ferreteria Ejemplo", last_approved_at: "2026-10-25T12:00:00Z" }])),
      report: vi.fn().mockResolvedValue(priceReport({
        summary: { ...priceReport().summary, increases: 2, decreases: 4, new_products: 2, discontinued: 1, anomalies: 3, median_change_pct: "4.20" },
        increases: [reportChange({ change_pct: "10.00" }), reportChange({ change_pct: "5.00" })],
      })),
    });
    await toRemito(api);

    await userEvent.click(screen.getByRole("button", { name: "Approve and save" }));
    expect(api.approve).toHaveBeenCalledWith("s1");

    expect(await screen.findByRole("heading", { level: 1, name: "Approved. The new costs are saved." })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Products (CSV)" })).toHaveAttribute("href", "/imports/s1/export?format=csv");
    expect(screen.getByRole("link", { name: "Rejected rows (XLSX)" })).toHaveAttribute("href", "/imports/s1/rejected?format=xlsx");
    expect(screen.queryByRole("button", { name: "Approve and save" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Change: / })).toBeNull();

    const up = await screen.findByRole("group", { name: /Went up/ });
    expect(up).toHaveTextContent("2");
    expect(up).toHaveTextContent("avg. +7.5 %");
    expect(screen.getByText("What changed since 01/10/2026")).toBeInTheDocument();
    const median = screen.getByRole("group", { name: /Median change/ });
    expect(median).toHaveTextContent("+4.20%");
    const anomalies = screen.getByRole("group", { name: /Anomalies to review/ });
    expect(anomalies).toHaveTextContent("3");
    await userEvent.click(within(anomalies).getByRole("button", { name: "See the price changes" }));
    expect(screen.getByRole("tab", { name: "Price changes" })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(screen.getByRole("tab", { name: "Ready files" }));
    const changed = screen.getByRole("list", { name: "What changed since 01/10/2026" });
    expect(changed).toHaveTextContent("Went down4");
    expect(changed).toHaveTextContent("New2");
    expect(changed).toHaveTextContent("No longer on the list1");

    await userEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Home" }));
    expect(await screen.findByRole("button", { name: /Load a new list/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Products (CSV)" })).toBeNull();
  });

  it("says plainly after signing that the first list had nothing to compare with", async () => {
    await toRemito(fakeApi());
    await userEvent.click(screen.getByRole("button", { name: "Approve and save" }));

    await screen.findByRole("heading", { level: 1, name: "Approved. The new costs are saved." });
    expect((await screen.findAllByText(/first list from Ferreteria Ejemplo|first approved list from Ferreteria Ejemplo/)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("group", { name: /Went up/ })).toBeNull();
    expect(screen.queryByRole("group", { name: /Median change/ })).toBeNull();
    expect(screen.queryByRole("group", { name: /Anomalies to review/ })).toBeNull();
  });

  it("keeps the sign button after an error and explains it", async () => {
    const api = fakeApi({ approve: vi.fn().mockRejectedValue(new ApiError(409, "no_accepted_rows", "nothing to approve")) });
    await toRemito(api);

    await userEvent.click(screen.getByRole("button", { name: "Approve and save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No row passed the checks");
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve and save" })).toBeEnabled());
    expect(screen.queryByRole("link", { name: "Products (CSV)" })).toBeNull();
  });

  it("goes back to the questions with Back", async () => {
    await toRemito(fakeApi());
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Pricing rules for this list" })).toBeInTheDocument();
  });

  it("addresses the user as vos in Spanish", async () => {
    renderWithI18n(<AppShell api={fakeApi()} />, "es");
    await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), new File(["a,b"], "lista.csv"));
    await userEvent.clear(screen.getByLabelText("Proveedor de lista.csv"));
    await userEvent.type(screen.getByLabelText("Proveedor de lista.csv"), "Ferreteria Ejemplo");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar importación" }));

    await screen.findByRole("heading", { level: 1, name: "Todo listo para aprobar" });
    expect(await screen.findByRole("group", { name: "Listos para usar" })).toHaveTextContent("5");
    expect(screen.getByRole("group", { name: "Para revisar" })).toHaveTextContent("no se exportan todavía");
    expect(screen.getByRole("list", { name: "Lo que tomamos como cierto" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Aprobar y guardar" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Aprobada. Los costos nuevos quedaron guardados." })).toBeInTheDocument();
  });
});
