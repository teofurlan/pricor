import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { previewPage } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { ApprovePanel } from "./ApprovePanel";
import { HeaderChoice } from "./HeaderChoice";

describe("HeaderChoice", () => {
  const candidates = [
    { row_index: 0, file_row: 1, cells: ["LISTA OCTUBRE", "", ""] },
    { row_index: 1, file_row: 2, cells: ["Codigo", "Descripcion", "Precio"] },
  ];

  it("shows each candidate row with its file row number", () => {
    renderWithI18n(<HeaderChoice candidates={candidates} busy={false} onChoose={vi.fn()} />);
    expect(screen.getByRole("radio", { name: /Row 2.*Codigo/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Row 1.*LISTA OCTUBRE/ })).toBeInTheDocument();
  });

  it("sends the zero-based row index of the chosen candidate", async () => {
    const onChoose = vi.fn();
    renderWithI18n(<HeaderChoice candidates={candidates} busy={false} onChoose={onChoose} />);
    expect(screen.getByRole("button", { name: "Use this row" })).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: /Row 2/ }));
    await userEvent.click(screen.getByRole("button", { name: "Use this row" }));
    expect(onChoose).toHaveBeenCalledWith(1);
  });

  it("lets the user say the sheet has no header", async () => {
    const onChoose = vi.fn();
    renderWithI18n(<HeaderChoice candidates={candidates} busy={false} onChoose={onChoose} />);
    await userEvent.click(screen.getByRole("button", { name: "This sheet has no header row" }));
    expect(onChoose).toHaveBeenCalledWith(null);
  });

  it("shows a single primary continue-without-header action when no candidates were found", async () => {
    const onChoose = vi.fn();
    renderWithI18n(<HeaderChoice candidates={[]} busy={false} onChoose={onChoose} />, "es");
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("button", { name: /Usar esta fila/ })).toBeNull();
    const button = screen.getByRole("button", { name: "Continuar sin encabezados" });
    expect(button.className).toContain("button--primary");
    await userEvent.click(button);
    expect(onChoose).toHaveBeenCalledWith(null);
  });
});

describe("waiting keys", () => {
  it("animates only the key that started the wait", async () => {
    const candidates = [{ row_index: 0, file_row: 1, cells: ["code", "price"] }, { row_index: 1, file_row: 2, cells: ["A1", "100"] }];
    const { rerender } = renderWithI18n(<HeaderChoice candidates={candidates} busy={false} onChoose={vi.fn()} />);
    const noHeader = screen.getAllByRole("button").at(-1)!;
    await userEvent.click(noHeader);
    rerender(<HeaderChoice candidates={candidates} busy onChoose={vi.fn()} />);
    const busyKeys = screen.getAllByRole("button").filter((key) => key.getAttribute("aria-busy") === "true");
    expect(busyKeys).toHaveLength(1);
    expect(busyKeys[0].textContent).toBe(noHeader.textContent);
  });

  it("animates the signature key while the import is being approved", async () => {
    const links = { products: { csv: "", xlsx: "" }, rejected: { csv: "", xlsx: "" } };
    const { rerender } = renderWithI18n(<ApprovePanel totals={previewPage().totals} approved={false} busy={false} links={links} onApprove={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve and generate file" }));
    rerender(<ApprovePanel totals={previewPage().totals} approved={false} busy links={links} onApprove={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Approve and generate file" })).toHaveAttribute("aria-busy", "true");
  });
});
