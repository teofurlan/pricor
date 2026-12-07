import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { StepTrace } from "./StepTrace";

describe("StepTrace", () => {
  const trace = [
    { step: "original", value: "1.210,00" },
    { step: "strip_vat", value: "1000.00" },
    { step: "rounding", value: "1000.00" },
  ];

  it("lists every step in order, from the original cell to the final value", () => {
    renderWithI18n(<StepTrace trace={trace} currency="ARS" />);
    const steps = screen.getAllByRole("listitem");
    expect(steps).toHaveLength(trace.length);
    expect(steps[0]).toHaveTextContent("#Original1.210,00");
    expect(steps[1]).toHaveTextContent("÷VAT removed1,000.00");
    expect(steps[2]).toHaveTextContent("=Cost without VAT1,000.00 ARS✱");
  });

  it("shortens long intermediate decimals for reading but keeps the exact value in a tooltip", () => {
    const long = "1720.66115702479338842975206611570247933884297520661157";
    renderWithI18n(
      <StepTrace
        trace={[
          { step: "strip_vat", value: long },
          { step: "rounding", value: "1720.66" },
        ]}
        currency="ARS"
      />,
    );
    const shown = screen.getByText((_, el) => Boolean(el?.classList.contains("trace__value") && el?.textContent === "1,720.6611…"));
    expect(shown).toHaveAttribute("title", long);
    const finalVal = screen.getByText((_, el) => Boolean(el?.classList.contains("trace__value") && el?.textContent === "1,720.66 ARS"));
    expect(finalVal).not.toHaveAttribute("title");
  });

  it("prints Spanish figures with the thousands dot and keeps the decimal column aligned", () => {
    renderWithI18n(
      <StepTrace trace={[{ step: "original", value: "3387" }, { step: "rounding", value: "3387.84" }]} currency="ARS" />,
      "es",
    );
    const values = Array.from(document.querySelectorAll(".trace__value"));
    expect(values[0]).toHaveTextContent("3.387");
    expect(values[1]).toHaveTextContent("3.387,84 ARS");
    expect(values[1].querySelector(".num-int")).toHaveTextContent("3.387");
    expect(values[1].querySelector(".num-frac")).toHaveTextContent(",84 ARS");
    expect(values[0].querySelector(".num-frac")).toBeEmptyDOMElement();
  });

  it("falls back to the raw step name for a step it does not know", () => {
    renderWithI18n(<StepTrace trace={[{ step: "new_step", value: "1" }]} currency={null} />);
    expect(screen.getByText("new_step")).toBeInTheDocument();
  });
});

describe("StepTrace unchanged steps", () => {
  const noop = [
    { step: "original", value: "3387.84" },
    { step: "parse_number", value: "3387.84" },
    { step: "apply_discounts", value: "3387.84" },
    { step: "strip_vat", value: "3387.84" },
    { step: "per_unit", value: "3387.84" },
    { step: "rounding", value: "3387.84" },
  ];

  it("keeps the original and the final cost and summarizes the steps that changed nothing", () => {
    renderWithI18n(<StepTrace trace={noop} currency="ARS" />);
    const steps = screen.getAllByRole("listitem");
    expect(steps).toHaveLength(2);
    expect(steps[0]).toHaveTextContent("#Original3,387.84");
    expect(steps[1]).toHaveTextContent("=Final cost3,387.84 ARS✱");
    expect(screen.getByText("No discounts · no VAT to remove · already a unit price")).toBeInTheDocument();
  });

  it("says the same in Spanish, with the first word capitalized and the Argentine format", () => {
    renderWithI18n(<StepTrace trace={noop} currency="ARS" />, "es");
    expect(screen.getAllByRole("listitem")[1]).toHaveTextContent("=Costo unitario3.387,84 ARS✱");
    expect(screen.getByText("Sin descuentos · sin IVA para quitar · ya es precio por unidad")).toBeInTheDocument();
    expect(screen.queryByText(/número|redondeado/)).toBeNull();
  });

  it("shows the VAT step when it changes the value and leaves it out of the summary", () => {
    const withVat = [
      { step: "original", value: "1210.00" },
      { step: "parse_number", value: "1210.00" },
      { step: "apply_discounts", value: "1210.00" },
      { step: "strip_vat", value: "1000.00" },
      { step: "per_unit", value: "1000.00" },
      { step: "rounding", value: "1000.00" },
    ];
    renderWithI18n(<StepTrace trace={withVat} currency="ARS" />);
    const steps = screen.getAllByRole("listitem");
    expect(steps).toHaveLength(3);
    expect(steps[1]).toHaveTextContent("÷VAT removed1,000.00");
    const summary = screen.getByText(/^No discounts/);
    expect(summary).toHaveTextContent("No discounts · already a unit price");
    expect(summary).not.toHaveTextContent(/VAT/);
  });

  it("shows the per-unit step when it changes the value", () => {
    renderWithI18n(
      <StepTrace trace={[
        { step: "original", value: "120.00" },
        { step: "strip_vat", value: "120.00" },
        { step: "per_unit", value: "10.00" },
        { step: "rounding", value: "10.00" },
      ]} currency="ARS" />,
    );
    expect(screen.getAllByRole("listitem")[1]).toHaveTextContent("÷Per unit10.00");
    expect(screen.getByText("No VAT to remove")).toBeInTheDocument();
  });

  it("shows the reading step when the original text is not already a plain number", () => {
    renderWithI18n(
      <StepTrace trace={[
        { step: "original", value: "$ 3.387,84" },
        { step: "parse_number", value: "3387.84" },
        { step: "rounding", value: "3387.84" },
      ]} currency="ARS" />,
      "es",
    );
    expect(screen.getAllByRole("listitem")[1]).toHaveTextContent("◇Leído como número3.387,84");
    expect(screen.queryByText(/Ya es un número/)).toBeNull();
  });

  it("compares exact decimal values, not their spelling, and prints no line when nothing was hidden", () => {
    renderWithI18n(
      <StepTrace trace={[
        { step: "original", value: "100" },
        { step: "apply_discounts", value: "100.00" },
        { step: "rounding", value: "100.00" },
      ]} currency="ARS" />,
    );
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("No discounts")).toBeInTheDocument();
    const { container } = renderWithI18n(<StepTrace trace={[{ step: "original", value: "100" }, { step: "rounding", value: "100.01" }]} currency="ARS" />);
    expect(container.querySelector(".trace__skipped")).toBeNull();
  });
});

describe("StepTrace conversion", () => {
  const converted = [
    { step: "parse_number", value: "2.588" },
    { step: "rounding", value: "2.59" },
    { step: "convert_currency", value: "4011.40", source: "2.588", rate: "1550" },
  ];

  it("shows the unrounded source and the rate under the conversion step", () => {
    renderWithI18n(<StepTrace trace={converted} currency="USD" convertedCurrency="ARS" />, "es");

    expect(screen.getByText("2,588 USD × 1.550 = 4.011,40 ARS")).toBeInTheDocument();
  });

  it("uses the language's number format in English", () => {
    renderWithI18n(<StepTrace trace={converted} currency="USD" convertedCurrency="ARS" />);

    expect(screen.getByText("2.588 USD × 1,550 = 4,011.40 ARS")).toBeInTheDocument();
  });

  it("prints nothing extra when the server sent no source", () => {
    renderWithI18n(<StepTrace trace={[converted[1], { step: "convert_currency", value: "4011.40" }]} currency="USD" convertedCurrency="ARS" />);

    expect(screen.queryByText(/×/)).toBeNull();
  });
});
