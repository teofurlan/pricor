import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import { es } from "../../shared/i18n/es";
import { column, question } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { QuestionsPanel } from "./QuestionsPanel";

describe("QuestionsPanel", () => {
  const vat = question({
    id: "price_includes_vat",
    text: { en: "Include VAT?", es: "¿Incluye IVA?" },
    options: [{ token: "yes", label: { en: "Yes", es: "Sí" } }, { token: "no", label: { en: "No", es: "No" } }],
  });

  it("asks one question at a time and waits for the answers", () => {
    renderWithI18n(<QuestionsPanel questions={[question(), vat]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} />);
    expect(screen.getAllByRole("group")).toHaveLength(1);
    expect(screen.getByRole("group", { name: "Which currency are the prices in?" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Include VAT?" })).toBeNull();
    expect(screen.getByRole("button", { name: "See the preview" })).toBeDisabled();
  });

  it("keeps answered questions above as a changeable history and shows the next one", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(<QuestionsPanel questions={[question(), vat]} answers={{ currency: "ARS" }} busy={false} onAnswer={onAnswer} onContinue={vi.fn()} />);
    const history = screen.getByRole("list", { name: "Answered questions" });
    expect(within(history).getByText("Which currency are the prices in?")).toBeInTheDocument();
    expect(within(history).getByText("Argentine pesos (ARS)")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Include VAT?" })).toBeInTheDocument();
    await userEvent.click(within(history).getByRole("button", { name: "Change" }));
    await userEvent.click(screen.getByRole("button", { name: /US dollars/ }));
    expect(onAnswer).toHaveBeenCalledWith("currency", "USD");
  });

  it("lets the user continue once none is open", async () => {
    const onContinue = vi.fn();
    renderWithI18n(<QuestionsPanel questions={[question()]} answers={{ currency: "ARS" }} busy={false} onAnswer={vi.fn()} onContinue={onContinue} />);
    await userEvent.click(screen.getByRole("button", { name: "See the preview" }));
    expect(onContinue).toHaveBeenCalled();
  });

  it("hides the inline chat by default, opens the assistant drawer on click, and marks its suggestion without choosing it", async () => {
    let resolve: (value: { reply: string; suggested_option: string | null }) => void = () => undefined;
    const onAsk = vi.fn(() => new Promise<{ reply: string; suggested_option: string | null }>((done) => { resolve = done; }));
    const onAnswer = vi.fn();
    renderWithI18n(<QuestionsPanel questions={[question()]} answers={{}} busy={false} onAnswer={onAnswer} onContinue={vi.fn()} onAsk={onAsk} />);
    expect(screen.queryByLabelText("Ask the assistant about this question")).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Assistant" })).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Have doubts? Ask the assistant" }));
    const drawer = await screen.findByRole("complementary", { name: "Assistant" });
    expect(within(drawer).getByText("Which currency are the prices in?")).toBeInTheDocument();

    await userEvent.type(within(drawer).getByLabelText("Ask the assistant about this question"), "The list says $ only");
    await userEvent.click(within(drawer).getByRole("button", { name: "Ask" }));
    expect(onAsk).toHaveBeenCalledWith("currency", "The list says $ only", []);
    expect(within(drawer).getByRole("button", { name: /Ask/ })).toHaveAttribute("aria-busy", "true");
    await act(async () => resolve({ reply: "A bare $ in an Argentine list usually means pesos.", suggested_option: "ARS" }));
    expect(within(drawer).getByText("The list says $ only")).toBeInTheDocument();
    expect(within(drawer).getByText("A bare $ in an Argentine list usually means pesos.")).toBeInTheDocument();
    const ars = screen.getByRole("button", { name: /Argentine pesos/ });
    expect(ars).toHaveAttribute("aria-pressed", "false");
    expect(ars).toHaveTextContent("Suggested in the conversation");
    expect(onAnswer).not.toHaveBeenCalled();

    await userEvent.click(within(drawer).getByRole("button", { name: "Close assistant" }));
    expect(screen.queryByRole("complementary", { name: "Assistant" })).toBeNull();
  });

  it("shows a generic Spanish message, not the English error, when asking fails unexpectedly", async () => {
    const onAsk = vi.fn().mockRejectedValue(new Error("Failed to fetch"));
    renderWithI18n(<QuestionsPanel questions={[question()]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} onAsk={onAsk} />, "es");
    await userEvent.click(screen.getByRole("button", { name: es["ask.open"] }));
    const drawer = await screen.findByRole("complementary", { name: es["ask.drawerTitle"] });
    await userEvent.type(within(drawer).getByLabelText(es["ask.label"]), "¿Cuál?");
    await userEvent.click(within(drawer).getByRole("button", { name: es["ask.send"] }));
    const alert = await within(drawer).findByRole("alert");
    expect(alert).toHaveTextContent("Ocurrió un error inesperado");
    expect(alert).not.toHaveTextContent("Failed to fetch");
  });

  it("keeps the question answerable when the assistant cannot be reached", async () => {
    const onAsk = vi.fn().mockRejectedValue(new ApiError(503, "model_unavailable", "down"));
    renderWithI18n(<QuestionsPanel questions={[question()]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} onAsk={onAsk} />);
    await userEvent.click(screen.getByRole("button", { name: "Have doubts? Ask the assistant" }));
    const drawer = await screen.findByRole("complementary", { name: "Assistant" });
    await userEvent.type(within(drawer).getByLabelText("Ask the assistant about this question"), "Which one?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Ask" }));
    expect(await within(drawer).findByRole("alert")).toHaveTextContent("The assistant is unavailable right now. You can still answer with the buttons.");
    expect(screen.getByRole("button", { name: /Argentine pesos/ })).toBeEnabled();
  });

  it("updates the assistant drawer when advancing to another question and closes when all are answered", async () => {
    const onAsk = vi.fn().mockResolvedValue({ reply: "Use ARS for local lists.", suggested_option: "ARS" });
    const { rerender } = renderWithI18n(
      <QuestionsPanel questions={[question(), vat]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} onAsk={onAsk} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Have doubts? Ask the assistant" }));
    const drawer = await screen.findByRole("complementary", { name: "Assistant" });
    await userEvent.type(within(drawer).getByLabelText("Ask the assistant about this question"), "What currency?");
    await userEvent.click(within(drawer).getByRole("button", { name: "Ask" }));
    expect(await within(drawer).findByText("Use ARS for local lists.")).toBeInTheDocument();

    // Advance to the next question: drawer updates context to VAT and starts a fresh thread.
    rerender(
      <QuestionsPanel questions={[question(), vat]} answers={{ currency: "ARS" }} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} onAsk={onAsk} />,
    );
    expect(within(drawer).getByText("Include VAT?")).toBeInTheDocument();
    expect(within(drawer).queryByText("Use ARS for local lists.")).toBeNull();

    // Answer the last question: drawer closes automatically.
    rerender(
      <QuestionsPanel questions={[question(), vat]} answers={{ currency: "ARS", price_includes_vat: "yes" }} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} onAsk={onAsk} />,
    );
    expect(screen.queryByRole("complementary", { name: "Assistant" })).toBeNull();
  });

  it("says so when there is nothing to ask", () => {
    renderWithI18n(<QuestionsPanel questions={[]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} />);
    expect(screen.getByText("Every question is answered.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "See the preview" })).toBeEnabled();
  });

  it("shows correct singular remaining count in English and Spanish", () => {
    const { rerender } = renderWithI18n(
      <QuestionsPanel questions={[question()]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} />,
      "en",
    );
    expect(screen.getByText("1 still to answer.")).toBeInTheDocument();

    rerender(
      <QuestionsPanel questions={[question()]} answers={{}} busy={false} onAnswer={vi.fn()} onContinue={vi.fn()} />,
      "es",
    );
    expect(screen.getByText("Falta 1 por responder.")).toBeInTheDocument();
  });

  it("renders live preview under questions panel with final cost column showing — until computed", () => {
    const sampleData = {
      header: ["Codigo", "Precio"],
      rows: [
        ["A1", "1210.00"],
        ["A2", "968.00"],
      ],
    };
    const testColumns = [
      column({ index: 0, header: "Codigo", role: "code", decided_by: "user" }),
      column({ index: 1, header: "Precio", role: "cost_price", decided_by: "user" }),
    ];

    const { rerender } = renderWithI18n(
      <QuestionsPanel
        questions={[]}
        answers={{}}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={sampleData}
        columns={testColumns}
      />,
    );

    // Section title
    expect(screen.getByRole("heading", { name: "Preview: first 5 rows" })).toBeInTheDocument();
    const previewTable = screen.getByTestId("sample-preview-table");

    // Final cost header exists
    expect(within(previewTable).getByText("Final cost")).toBeInTheDocument();

    // Shows — when not computed
    const dashes = within(previewTable).getAllByText("—");
    expect(dashes.length).toBeGreaterThanOrEqual(2);

    // Re-render with computed final costs
    rerender(
      <QuestionsPanel
        questions={[]}
        answers={{ currency: "ARS" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={sampleData}
        columns={testColumns}
        finalCosts={["1000.00 ARS", "800.00 ARS"]}
      />,
    );

    expect(within(previewTable).getByText("1000.00 ARS")).toBeInTheDocument();
    expect(within(previewTable).getByText("800.00 ARS")).toBeInTheDocument();
  });

  it("does not strip VAT in the live example before vat_rate is confirmed", () => {
    const vatRate = question({
      id: "vat_rate",
      text: { en: "Which VAT rate is included in the prices?", es: "¿Qué alícuota de IVA incluyen los precios?" },
      options: [
        { token: "constant:21", label: { en: "21%", es: "21 %" } },
        { token: "constant:10.5", label: { en: "10.5%", es: "10,5 %" } },
      ],
      allows_custom: true,
    });
    const sampleData = { header: ["Codigo", "Precio"], rows: [["A1", "1105.00"]] };
    const testColumns = [
      column({ index: 0, header: "Codigo", role: "code", decided_by: "user" }),
      column({ index: 1, header: "Precio", role: "cost_price", decided_by: "user" }),
    ];

    const { rerender } = renderWithI18n(
      <QuestionsPanel
        questions={[vat, vatRate]}
        answers={{ price_includes_vat: "yes" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={sampleData}
        columns={testColumns}
      />,
    );

    const tape = screen.getByRole("region", { name: "Live example from your file" });
    expect(within(tape).queryByText("VAT removed")).toBeNull();
    expect(within(tape).getByText("Answer the rules to calculate")).toBeInTheDocument();

    rerender(
      <QuestionsPanel
        questions={[vat, vatRate]}
        answers={{ price_includes_vat: "yes", vat_rate: "constant:10.5" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={sampleData}
        columns={testColumns}
      />,
    );

    expect(within(tape).getByText("VAT removed")).toBeInTheDocument();
    expect(within(tape).getByText("Estimated unit cost")).toBeInTheDocument();
    const steps = within(tape).getAllByRole("listitem");
    expect(steps[1]).toHaveTextContent("1000.00");
    expect(steps[2]).toHaveTextContent("1000.00");
  });

  function renderLiveCurrency(cell: string, answer: string) {
    renderWithI18n(
      <QuestionsPanel
        questions={[question()]}
        answers={{ currency: answer }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={{ header: ["Codigo", "Precio", "Moneda"], rows: [["A1", "3387.84", cell]] }}
        columns={[
          column({ index: 0, header: "Codigo", role: "code", decided_by: "user" }),
          column({ index: 1, header: "Precio", role: "cost_price", decided_by: "user" }),
          column({ index: 2, header: "Moneda", role: "currency", decided_by: "user" }),
        ]}
      />,
    );
  }

  it.each([
    { name: "pesos row", cell: "$", answer: 'map:{"$":"ARS","u$s":"USD"}', total: "3387.84 ARS" },
    { name: "dollar row written with other case and spaces", cell: " U$S ", answer: 'map:{"$":"ARS","u$s":"USD"}', total: "3387.84 USD" },
    { name: "one currency for the whole list", cell: "$", answer: "USD", total: "3387.84 USD" },
  ])("shows the row's currency in the live example: $name", ({ cell, answer, total }) => {
    renderLiveCurrency(cell, answer);

    const tape = screen.getByRole("region", { name: "Live example from your file" });
    expect(within(tape).getAllByRole("listitem")[1]).toHaveTextContent(total);
    expect(tape).not.toHaveTextContent("map:");
  });

  it.each([
    { name: "a cell the map does not cover", cell: "€", answer: 'map:{"$":"ARS","u$s":"USD"}' },
    { name: "a cell named like an object property", cell: "constructor", answer: 'map:{"$":"ARS"}' },
    { name: "a map that cannot be read", cell: "$", answer: "map:{broken" },
    { name: "an unknown code", cell: "$", answer: "column" },
  ])("never prints an internal code in the live example: $name", ({ cell, answer }) => {
    renderLiveCurrency(cell, answer);

    const tape = screen.getByRole("region", { name: "Live example from your file" });
    expect(within(tape).getByText("Answer the rules to calculate")).toBeInTheDocument();
    expect(tape).not.toHaveTextContent(answer);
  });

  it("uses the file's vat_rate column in the live example when numeric, and waits when unreadable, zero, or asked", () => {
    const testColumns = [
      column({ index: 0, header: "Codigo", role: "code", decided_by: "user" }),
      column({ index: 1, header: "Precio", role: "cost_price", decided_by: "user" }),
      column({ index: 2, header: "IVA", role: "vat_rate", decided_by: "user" }),
    ];

    const { rerender } = renderWithI18n(
      <QuestionsPanel
        questions={[vat, question()]}
        answers={{ price_includes_vat: "yes" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={{ header: ["Codigo", "Precio", "IVA"], rows: [["A1", "1105.00", "10,5%"]] }}
        columns={testColumns}
      />,
    );

    const tape = screen.getByRole("region", { name: "Live example from your file" });
    expect(within(tape).getByText("VAT removed")).toBeInTheDocument();
    expect(within(tape).getAllByRole("listitem")[1]).toHaveTextContent("1000.00");

    // 0% exempt row in the VAT column: no VAT stripped.
    rerender(
      <QuestionsPanel
        questions={[vat, question()]}
        answers={{ price_includes_vat: "yes" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={{ header: ["Codigo", "Precio", "IVA"], rows: [["A1", "1210.00", "0%"]] }}
        columns={testColumns}
      />,
    );

    expect(within(tape).queryByText("VAT removed")).toBeNull();

    // Unreadable code in the VAT column: do not guess 21%.
    rerender(
      <QuestionsPanel
        questions={[vat, question()]}
        answers={{ price_includes_vat: "yes" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={{ header: ["Codigo", "Precio", "IVA"], rows: [["A1", "1210.00", "G"]] }}
        columns={testColumns}
      />,
    );

    expect(within(tape).queryByText("VAT removed")).toBeNull();
    expect(within(tape).getByText("Answer the rules to calculate")).toBeInTheDocument();

    // Open vat_rate question takes precedence over the column until answered.
    const vatRate = question({
      id: "vat_rate",
      text: { en: "Which VAT rate?", es: "¿Qué IVA?" },
      options: [{ token: "constant:21", label: { en: "21%", es: "21 %" } }],
    });
    rerender(
      <QuestionsPanel
        questions={[vat, vatRate]}
        answers={{ price_includes_vat: "yes" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={{ header: ["Codigo", "Precio", "IVA"], rows: [["A1", "1105.00", "10,5%"]] }}
        columns={testColumns}
      />,
    );

    expect(within(tape).queryByText("VAT removed")).toBeNull();

    // Once vat_rate is answered, the confirmed answer overrides the column.
    rerender(
      <QuestionsPanel
        questions={[vat, vatRate]}
        answers={{ price_includes_vat: "yes", vat_rate: "constant:21" }}
        busy={false}
        onAnswer={vi.fn()}
        onContinue={vi.fn()}
        sample={{ header: ["Codigo", "Precio", "IVA"], rows: [["A1", "1210.00", "10,5%"]] }}
        columns={testColumns}
      />,
    );

    expect(within(tape).getByText("VAT removed")).toBeInTheDocument();
    expect(within(tape).getAllByRole("listitem")[1]).toHaveTextContent("1000.00");
  });
});
