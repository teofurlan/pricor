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
    expect(screen.getByText("Su valor: 10,5 %")).toBeInTheDocument();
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
