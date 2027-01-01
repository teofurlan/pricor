import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../test/render";
import { question } from "../../test/fixtures";
import { QuestionCard } from "./QuestionCard";

describe("QuestionCard", () => {
  const suggestion = { suggested_by: "gemma", option: "USD", confidence: 0.6, calibrated: false, evidence: [] };

  it("never preselects an option, even when the model made a suggestion", () => {
    renderWithI18n(<QuestionCard question={question({ suggestion })} answer={undefined} onAnswer={vi.fn()} />);

    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(2);
    expect(buttons.every((button) => button.getAttribute("aria-pressed") === "false")).toBe(true);
    expect(screen.getByText("Automatic suggestion · medium confidence")).toHaveAttribute("title", "Suggested automatically, medium confidence (60%). Check it before accepting.");
  });

  it("does not commit an option when navigating with keyboard arrow keys", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(<QuestionCard question={question()} answer={undefined} onAnswer={onAnswer} />);
    const first = screen.getByRole("button", { name: /Argentine pesos/ });
    first.focus();
    await userEvent.keyboard("{ArrowDown}{ArrowRight}");
    expect(onAnswer).not.toHaveBeenCalled();
  });

  it("puts the suggestion badge on the suggested option only", () => {
    renderWithI18n(<QuestionCard question={question({ suggestion })} answer={undefined} onAnswer={vi.fn()} />);
    const usd = screen.getByRole("button", { name: /US dollars/ });
    const ars = screen.getByRole("button", { name: /Argentine pesos/ });
    expect(within(usd).getByText("Automatic suggestion · medium confidence")).toHaveAttribute("title", "Suggested automatically, medium confidence (60%). Check it before accepting.");
    expect(within(ars).queryByText(/Automatic suggestion/)).toBeNull();
  });

  it("reports the token the user picks", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(<QuestionCard question={question()} answer={undefined} onAnswer={onAnswer} />);
    await userEvent.click(screen.getByRole("button", { name: /Argentine pesos/ }));
    expect(onAnswer).toHaveBeenCalledWith("currency", "ARS");
  });

  it("marks the stored answer as chosen", () => {
    renderWithI18n(<QuestionCard question={question()} answer="USD" onAnswer={vi.fn()} />);
    expect(screen.getByRole("button", { name: /US dollars/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("explains why it asks in Spanish", () => {
    renderWithI18n(<QuestionCard question={question({ reason: "the currency of the prices is not known" })} answer={undefined} onAnswer={vi.fn()} />, "es");
    expect(screen.getByText("Por qué lo preguntamos: no se sabe en qué moneda están los precios")).toBeInTheDocument();
  });

  it("shows a typed value the way the interface language writes it", () => {
    const vat = question({ id: "vat_rate", allows_custom: true });
    const { unmount } = renderWithI18n(<QuestionCard question={vat} answer="constant:10.5" onAnswer={vi.fn()} />, "es");
    expect(screen.getByText("Tu valor: 10,5 %")).toBeInTheDocument();
    unmount();
    renderWithI18n(<QuestionCard question={vat} answer="constant:10.5" onAnswer={vi.fn()} />);
    expect(screen.getByText("Your value: 10.5%")).toBeInTheDocument();
  });

  it("asks in the interface language", () => {
    renderWithI18n(<QuestionCard question={question()} answer={undefined} onAnswer={vi.fn()} />, "es");
    expect(screen.getByText("¿En qué moneda están los precios?")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Pesos argentinos/ })).toBeInTheDocument();
  });

  it("accepts a custom constant when the question allows it", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(
      <QuestionCard question={question({ id: "vat_rate", allows_custom: true })} answer={undefined} onAnswer={onAnswer} />,
    );
    await userEvent.type(screen.getByLabelText("Another value"), "27");
    await userEvent.click(screen.getByRole("button", { name: "Use this value" }));
    expect(onAnswer).toHaveBeenCalledWith("vat_rate", "constant:27");
  });

  it("says nothing about the reason when the answer was reused and has none", () => {
    const { container } = renderWithI18n(<QuestionCard question={question({ reason: "" })} answer="ARS" onAnswer={vi.fn()} />, "es");
    expect(container.querySelector(".question__reason")).toBeNull();
  });

  it("refuses a custom value that is not a number and says why", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(
      <QuestionCard question={question({ id: "vat_rate", allows_custom: true })} answer={undefined} onAnswer={onAnswer} />,
    );
    await userEvent.type(screen.getByLabelText("Another value"), "45,sfdgsdfgsd");
    expect(screen.getByRole("button", { name: "Use this value" })).toBeDisabled();
    expect(screen.getByText("Enter a percentage between 0 and 100, such as 10,5.")).toBeInTheDocument();
    expect(onAnswer).not.toHaveBeenCalled();
  });

  it("accepts a decimal comma and sends the value with a decimal point", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(
      <QuestionCard question={question({ id: "vat_rate", allows_custom: true })} answer={undefined} onAnswer={onAnswer} />,
    );
    await userEvent.type(screen.getByLabelText("Another value"), "10,5");
    await userEvent.click(screen.getByRole("button", { name: "Use this value" }));
    expect(onAnswer).toHaveBeenCalledWith("vat_rate", "constant:10.5");
  });

  it("refuses a VAT rate above 100 and a pack of zero units", async () => {
    const { unmount } = renderWithI18n(
      <QuestionCard question={question({ id: "vat_rate", allows_custom: true })} answer={undefined} onAnswer={vi.fn()} />,
    );
    await userEvent.type(screen.getByLabelText("Another value"), "150");
    expect(screen.getByRole("button", { name: "Use this value" })).toBeDisabled();
    unmount();

    renderWithI18n(
      <QuestionCard question={question({ id: "units_per_pack", allows_custom: true })} answer={undefined} onAnswer={vi.fn()} />,
    );
    await userEvent.type(screen.getByLabelText("Another value"), "0");
    expect(screen.getByRole("button", { name: "Use this value" })).toBeDisabled();
    expect(screen.getByText("Enter a number greater than 0, such as 12.")).toBeInTheDocument();
  });
});

describe("QuestionCard with grouped options", () => {
  const grouped = question({
    id: "fx_conversion",
    text: { en: "Convert?", es: "¿Se convierte?" },
    options: [
      { token: "keep", label: { en: "Keep", es: "Mantener" }, group: "primary" },
      { token: "oficial:venta", label: { en: "Official, sell", es: "Oficial, venta" }, group: "primary" },
      { token: "manual", label: { en: "Type a rate", es: "Escribir cotización" }, group: "primary" },
      { token: "blue:venta", label: { en: "Blue, sell", es: "Blue, venta" }, group: "more" },
      { token: "bolsa:compra", label: { en: "MEP, buy", es: "MEP, compra" }, group: "more" },
    ],
  });

  it("keeps the primary options as buttons and puts the rest in one labeled select", () => {
    renderWithI18n(<QuestionCard question={grouped} answer={undefined} onAnswer={vi.fn()} />);

    expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual(["Keep", "Official, sell", "Type a rate"]);
    const select = screen.getByRole("combobox", { name: "Another rate…" });
    expect(within(select).getAllByRole("option").map((option) => option.textContent)).toEqual(["Another rate…", "Blue, sell", "MEP, buy"]);
    expect(select).toHaveValue("");
  });

  it("answers exactly like a button when a rate is picked from the select", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(<QuestionCard question={grouped} answer={undefined} onAnswer={onAnswer} />);

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Another rate…" }), "bolsa:compra");

    expect(onAnswer).toHaveBeenCalledWith("fx_conversion", "bolsa:compra");
  });

  it("shows a stored answer that lives in the select as selected, and no button as pressed", () => {
    renderWithI18n(<QuestionCard question={grouped} answer="blue:venta" onAnswer={vi.fn()} />);

    expect(screen.getByRole("combobox", { name: "Another rate…" })).toHaveValue("blue:venta");
    expect(screen.getAllByRole("button").every((button) => button.getAttribute("aria-pressed") === "false")).toBe(true);
  });

  it("marks a suggestion that lives in the select without choosing it", () => {
    const suggestion = { suggested_by: "gemma", option: "blue:venta", confidence: 0.7, calibrated: false, evidence: [] };
    renderWithI18n(<QuestionCard question={{ ...grouped, suggestion }} answer={undefined} onAnswer={vi.fn()} />);

    const select = screen.getByRole("combobox", { name: "Another rate…" });
    expect(select).toHaveValue("");
    expect(screen.getByText("Automatic suggestion · medium confidence")).toBeInTheDocument();
  });

  it("labels the select in Spanish", () => {
    renderWithI18n(<QuestionCard question={grouped} answer={undefined} onAnswer={vi.fn()} />, "es");

    expect(screen.getByRole("combobox", { name: "Otra cotización…" })).toBeInTheDocument();
  });

  it("renders questions without groups exactly as before", () => {
    renderWithI18n(<QuestionCard question={question()} answer={undefined} onAnswer={vi.fn()} />);

    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getAllByRole("button")).toHaveLength(2);
  });
});

describe("QuestionCard with a currency that contradicts the file", () => {
  const mismatch = { chosen: "ARS", rows: 40, total_rows: 304, found: ["USD"], confirmed: false };
  const detected = { token: 'map:{"$":"ARS","u$s":"USD"}', label: { en: "Detected", es: "Detectado" } };
  const title = "Tu respuesta no coincide con el archivo";

  it("says how many rows are affected and asks before going on", async () => {
    const onAnswer = vi.fn();
    const asked = question({ options: [detected, ...question().options] });
    renderWithI18n(<QuestionCard question={asked} answer={undefined} mismatch={mismatch} onAnswer={onAnswer} />, "es");

    expect(screen.getByRole("alert", { name: title })).toHaveTextContent("en el archivo 40 de 304 filas están en USD");
    await userEvent.click(screen.getByRole("button", { name: "Usar las monedas del archivo" }));
    expect(onAnswer).toHaveBeenLastCalledWith("currency", detected.token);
    await userEvent.click(screen.getByRole("button", { name: "Guardar todo en ARS" }));
    expect(onAnswer).toHaveBeenLastCalledWith("currency", "ARS", true);
  });

  it("offers only the confirmation when the file's currencies were not all recognized", () => {
    renderWithI18n(<QuestionCard question={question()} answer={undefined} mismatch={{ ...mismatch, rows: 1 }} onAnswer={vi.fn()} />, "es");
    expect(screen.getByRole("alert", { name: title })).toHaveTextContent("1 de 304 filas está en USD");
    expect(screen.queryByRole("button", { name: "Usar las monedas del archivo" })).toBeNull();
  });

  it("says nothing once the answer was confirmed", () => {
    renderWithI18n(<QuestionCard question={question()} answer="ARS" mismatch={{ ...mismatch, confirmed: true }} onAnswer={vi.fn()} />, "es");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("QuestionCard with import-note pre-fill and conflicts", () => {
  const noteSuggestion = {
    suggested_by: "note",
    option: "USD",
    confidence: 0.95,
    calibrated: false,
    evidence: [],
    cites_note: true,
  };

  it("pre-selects an uncontested note option with a one-tap Confirm button and never auto-submits", async () => {
    const onAnswer = vi.fn();
    renderWithI18n(
      <QuestionCard
        question={question({ suggestion: noteSuggestion })}
        answer={undefined}
        note="Los precios estan en dolares"
        onAnswer={onAnswer}
      />,
      "es",
    );

    expect(onAnswer).not.toHaveBeenCalled();
    const usd = screen.getByRole("button", { name: /Dólares estadounidenses/ });
    expect(usd).toHaveAttribute("data-prefilled", "true");
    expect(within(usd).getByText("De tu nota")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    expect(onAnswer).toHaveBeenCalledWith("currency", "USD");
  });

  it("does not offer to save a note when confirming a note-prefilled answer", () => {
    renderWithI18n(
      <QuestionCard
        question={question({ suggestion: noteSuggestion })}
        answer="USD"
        note="Los precios estan en dolares"
        onAnswer={vi.fn()}
        onRemember={vi.fn()}
      />,
      "es",
    );

    expect(screen.queryByRole("button", { name: "Guardar como nota" })).toBeNull();
  });

  it("shows both sides and pre-selects nothing when the note contradicts the file", async () => {
    const onAnswer = vi.fn();
    const vat = question({
      id: "price_includes_vat",
      text: { en: "Do prices include VAT?", es: "¿Los precios incluyen IVA?" },
      options: [
        { token: "yes", label: { en: "Yes, VAT is included", es: "Sí, incluyen IVA" } },
        { token: "no", label: { en: "No, net of VAT", es: "No, son sin IVA" } },
      ],
      suggestion: null,
      note_conflict: {
        note_option: "yes",
        file_option: "no",
        file_evidence: [{ column_index: 2, sample: "PRECIO S/IVA" }],
      },
    });
    renderWithI18n(
      <QuestionCard question={vat} answer={undefined} note="Los precios ya tienen IVA" onAnswer={onAnswer} />,
      "es",
    );

    expect(screen.getByText("Tu nota y el archivo dicen cosas distintas")).toBeInTheDocument();
    expect(screen.getByText(/PRECIO S\/IVA/)).toBeInTheDocument();
    expect(screen.getByText(/Los precios ya tienen IVA/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirmar" })).toBeNull();
    const yesBtn = screen.getByRole("button", { name: /Sí, incluyen IVA/ });
    const noBtn = screen.getByRole("button", { name: /No, son sin IVA/ });
    expect(yesBtn).not.toHaveAttribute("data-prefilled");
    expect(noBtn).not.toHaveAttribute("data-prefilled");
    expect(within(yesBtn).getByText("De tu nota")).toBeInTheDocument();
    expect(within(noBtn).getByText("Según el archivo")).toBeInTheDocument();

    await userEvent.click(noBtn);
    expect(onAnswer).toHaveBeenCalledWith("price_includes_vat", "no");
  });

  it("accepts chained constant discount values like 10+5", async () => {
    const onAnswer = vi.fn();
    const discounts = question({
      id: "discounts",
      text: { en: "Apply a discount?", es: "¿Aplicar descuento?" },
      options: [{ token: "none", label: { en: "No discount", es: "Sin descuento" } }],
      allows_custom: true,
    });
    renderWithI18n(<QuestionCard question={discounts} answer={undefined} onAnswer={onAnswer} />, "es");

    await userEvent.type(screen.getByLabelText("Otro valor"), "10+5,5");
    await userEvent.click(screen.getByRole("button", { name: "Usar este valor" }));
    expect(onAnswer).toHaveBeenCalledWith("discounts", "constant:10+5.5");
  });
});
