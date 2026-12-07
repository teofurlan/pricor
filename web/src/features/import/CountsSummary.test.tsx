import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { previewPage } from "../../test/fixtures";
import { CountsSummary } from "./CountsSummary";

describe("CountsSummary", () => {
  it("shows accepted plus rejected equal to the data rows", () => {
    renderWithI18n(<CountsSummary totals={previewPage().totals} />);
    expect(screen.getByLabelText("Accepted")).toHaveTextContent("5");
    expect(screen.getByLabelText("Rejected")).toHaveTextContent("1");
    expect(screen.getByLabelText("Data rows")).toHaveTextContent("6");
  });

  it("states the skipped rows so nothing disappears unexplained", () => {
    renderWithI18n(<CountsSummary totals={previewPage().totals} />);
    expect(screen.getByText(/Not counted as products: 1 empty, 1 total, 1 preamble/)).toBeInTheDocument();
  });

  it("flags a mismatch instead of hiding it", () => {
    const totals = { ...previewPage().totals, data_rows: 9 };
    renderWithI18n(<CountsSummary totals={totals} />);
    expect(screen.getByRole("alert")).toHaveTextContent("do not add up");
  });
});
