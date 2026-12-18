import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { previewPage } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { RejectedList } from "./RejectedList";

describe("RejectedList", () => {
  it("lists every rejected row by its number in the supplier's file", () => {
    renderWithI18n(<RejectedList rows={previewPage().totals.rejected_rows} />);
    const item = screen.getByRole("listitem");
    expect(item).toHaveTextContent("Row 8");
    expect(item).toHaveTextContent("cannot parse 'abc'");
  });

  it("shows each reason in Spanish, and a generic sentence for one it does not know", () => {
    const rows = [{ row_number: 4, reasons: ["Costo: unit_price is empty", "a reason nobody wrote a rule for"] }];
    const { container } = renderWithI18n(<RejectedList rows={rows} />, "es");
    expect(container).toHaveTextContent("Costo: la celda está vacía y hace falta el precio unitario");
    expect(container).toHaveTextContent("Esta fila tiene un problema que no pudimos describir");
    expect(container).not.toHaveTextContent("is empty");
    expect(container).not.toHaveTextContent("nobody wrote");
  });

  it("says plainly when nothing was rejected", () => {
    renderWithI18n(<RejectedList rows={[]} />);
    expect(screen.getByText("No rows were rejected.")).toBeInTheDocument();
  });

  it("paginates very long rejected lists in batches of 50", async () => {
    const many = Array.from({ length: 65 }, (_, index) => ({ row_number: index + 2, reasons: [`bad row ${index + 2}`] }));
    renderWithI18n(<RejectedList rows={many} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(50);
    await userEvent.click(screen.getByRole("button", { name: "Show more (15 left)" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(65);
  });
});
