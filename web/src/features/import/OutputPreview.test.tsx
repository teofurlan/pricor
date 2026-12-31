import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ExportSheet } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { OutputPreview } from "./OutputPreview";

const sheet: ExportSheet = { header: ["SKU", "Costo"], rows: [["00123", "1000.00"], ["A2", "800.00"]], total: 1057 };
const cells = (table: HTMLElement) => within(table).getAllByRole("row").map((row) => row.textContent);

describe("OutputPreview", () => {
  it("shows the file's own columns and rows, and how many there are in all", async () => {
    const load = vi.fn().mockResolvedValue(sheet);
    renderWithI18n(<OutputPreview load={load} sessionId="s1" revision="a" />);

    expect(cells(await screen.findByRole("table", { name: "Your file will look like this" }))).toEqual(["SKUCosto", "001231000.00", "A2800.00"]);
    expect(screen.getByText("First 2 of 1,057 rows")).toBeInTheDocument();
    expect(load).toHaveBeenCalledWith("s1", 5);
  });

  it("reads the file again when something that changes it changes, keeping the last one meanwhile", async () => {
    let answer: (next: ExportSheet) => void = () => undefined;
    const load = vi.fn().mockResolvedValueOnce(sheet).mockReturnValueOnce(new Promise<ExportSheet>((resolve) => { answer = resolve; }));
    const { rerender } = renderWithI18n(<OutputPreview load={load} sessionId="s1" revision="a" />);
    await screen.findByRole("table");

    rerender(<OutputPreview load={load} sessionId="s1" revision="b" />);
    expect(screen.getByRole("table")).toHaveTextContent("1000.00");
    expect(screen.getByRole("region")).toHaveAttribute("aria-busy", "true");
    answer({ ...sheet, rows: [["00123", "1100.00"]] });
    await waitFor(() => expect(screen.getByRole("table")).toHaveTextContent("1100.00"));
    expect(screen.getByRole("region")).toHaveAttribute("aria-busy", "false");
  });

  it("lets the standard columns be chosen and reads the file again once they are saved", async () => {
    const columns = [{ field: "supplier_code", name: "SKU", standard_name: "supplier_code", visible: true }, { field: "description", name: "description", standard_name: "description", visible: true }];
    const load = vi.fn().mockResolvedValue({ ...sheet, columns });
    const saved = { customized: true, hidden: ["description"], names: {} };
    const columnsApi = { getStandardColumns: vi.fn(), chooseStandardColumns: vi.fn().mockResolvedValue(saved), resetStandardColumns: vi.fn() };
    renderWithI18n(<OutputPreview load={load} sessionId="s1" revision="a" columnsApi={columnsApi} />);

    await userEvent.click(await screen.findByRole("button", { name: "Choose columns" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Description" }));
    await userEvent.click(screen.getByRole("button", { name: "Save columns" }));
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
  });

  it("offers no choice of columns with a format of the store's own", async () => {
    const columnsApi = { getStandardColumns: vi.fn(), chooseStandardColumns: vi.fn(), resetStandardColumns: vi.fn() };
    renderWithI18n(<OutputPreview load={vi.fn().mockResolvedValue({ ...sheet, columns: null })} sessionId="s1" revision="a" columnsApi={columnsApi} />);
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "Choose columns" })).toBeNull();
  });

  it("says which currency the selling price is in, and how to write it when the rows differ", async () => {
    const load = vi.fn()
      .mockResolvedValueOnce({ ...sheet, selling_price_currencies: ["ARS"] })
      .mockResolvedValueOnce({ ...sheet, selling_price_currencies: ["ARS", "USD"] })
      .mockResolvedValueOnce({ ...sheet, selling_price_currencies: null });
    const { rerender } = renderWithI18n(<OutputPreview load={load} sessionId="s1" revision="a" />);
    expect(await screen.findByText("The selling price is in ARS.")).toBeInTheDocument();

    rerender(<OutputPreview load={load} sessionId="s1" revision="b" />);
    expect(await screen.findByText(/different currency depending on the row: ARS, USD\..*“Selling price currency”/)).toBeInTheDocument();

    rerender(<OutputPreview load={load} sessionId="s1" revision="c" />);
    await waitFor(() => expect(screen.queryByText(/selling price is in/i)).toBeNull());
  });

  it("never leaves an outdated file on screen when it cannot be read again", async () => {
    const load = vi.fn().mockResolvedValueOnce(sheet).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(sheet);
    const { rerender } = renderWithI18n(<OutputPreview load={load} sessionId="s1" revision="a" />);
    await screen.findByRole("table");

    rerender(<OutputPreview load={load} sessionId="s1" revision="b" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't show the file. You can still approve: nothing in your list changed.");
    expect(screen.queryByRole("table")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table")).toHaveTextContent("1000.00");
  });
});
