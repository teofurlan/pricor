import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { previewPage } from "../../test/fixtures";
import { renderWithI18n } from "../../test/render";
import { ApprovePanel } from "./ApprovePanel";

describe("ApprovePanel", () => {
  const links = {
    products: { csv: "/imports/s1/export?format=csv", xlsx: "/imports/s1/export?format=xlsx" },
    rejected: { csv: "/imports/s1/rejected?format=csv", xlsx: "/imports/s1/rejected?format=xlsx" },
  };

  it("says what approving does, with the counts, before asking for the signature", async () => {
    const onApprove = vi.fn();
    renderWithI18n(<ApprovePanel totals={previewPage().totals} approved={false} busy={false} links={links} onApprove={onApprove} />);
    expect(screen.getByText(/5 products will be saved/)).toBeInTheDocument();
    expect(screen.getByText(/1 rejected row stays out/)).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Approve and generate file" }));
    expect(onApprove).toHaveBeenCalled();
  });

  it("offers every download once approved", () => {
    renderWithI18n(<ApprovePanel totals={previewPage().totals} approved busy={false} links={links} onApprove={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Approve and generate file" })).toBeNull();
    expect(screen.getByRole("link", { name: "Products (CSV)" })).toHaveAttribute("href", links.products.csv);
    expect(screen.getByRole("link", { name: "Products (XLSX)" })).toHaveAttribute("href", links.products.xlsx);
    expect(screen.getByRole("link", { name: "Rejected rows (CSV)" })).toHaveAttribute("href", links.rejected.csv);
    expect(screen.getByRole("link", { name: "Rejected rows (XLSX)" })).toHaveAttribute("href", links.rejected.xlsx);
  });

  it("names each file once and offers its formats as small keys beside it", () => {
    renderWithI18n(<ApprovePanel totals={previewPage().totals} approved busy={false} links={links} onApprove={vi.fn()} />);
    const downloads = screen.getByRole("list", { name: "Downloads" });
    const [products, rejected] = within(downloads).getAllByRole("listitem");
    expect(within(products).getByText("Products")).toBeInTheDocument();
    expect(within(products).getAllByRole("link").map((link) => link.textContent)).toEqual(["XLSX", "CSV"]);
    expect(within(rejected).getByText("Rejected rows")).toBeInTheDocument();
    expect(within(rejected).getAllByRole("link").map((link) => link.textContent)).toEqual(["XLSX", "CSV"]);
  });

  it("shows the first rows of the exported products file exactly as it was written", () => {
    const sheet = { header: ["supplier_code", "description", "unit_cost_net"], rows: [["A1", "Bolt, 6 mm", "1000.00"], ["B2", "Nut", "2420.00"]], total: 5 };
    renderWithI18n(<ApprovePanel totals={previewPage().totals} approved busy={false} links={links} sheets={{ products: sheet }} onApprove={vi.fn()} />);
    const table = screen.getByRole("table", { name: "The products file" });
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(sheet.header);
    expect(within(table).getByText("Bolt, 6 mm")).toBeInTheDocument();
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(screen.getByText("First 2 of 5 rows")).toBeInTheDocument();
  });

  it("does not preview the file before the import is approved", () => {
    const sheet = { header: ["supplier_code"], rows: [["A1"]], total: 1 };
    renderWithI18n(<ApprovePanel totals={previewPage().totals} approved={false} busy={false} links={links} sheets={{ products: sheet, rejected: sheet }} onApprove={vi.fn()} />);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("previews the rejected-rows file too, or says plainly that it is empty", () => {
    const products = { header: ["supplier_code"], rows: [["A1"]], total: 1 };
    const rejected = { header: ["source_row", "reasons", "Codigo"], rows: [["8", "cost: cannot parse 'abc'", "X9"]], total: 1 };
    const { unmount } = renderWithI18n(<ApprovePanel totals={previewPage().totals} approved busy={false} links={links} sheets={{ products, rejected }} onApprove={vi.fn()} />);
    const table = screen.getByRole("table", { name: "The rejected-rows file" });
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(rejected.header);
    expect(within(table).getByText("cost: cannot parse 'abc'")).toBeInTheDocument();
    unmount();
    renderWithI18n(<ApprovePanel totals={previewPage().totals} approved busy={false} links={links} sheets={{ products, rejected: { header: ["source_row", "reasons"], rows: [], total: 0 } }} onApprove={vi.fn()} />);
    expect(screen.queryByRole("table", { name: "The rejected-rows file" })).toBeNull();
    expect(screen.getByText("No rows were rejected.")).toBeInTheDocument();
  });
});

describe("ApprovePanel waiting key", () => {
  it("animates the signature key while the import is being approved", async () => {
    const links = { products: { csv: "", xlsx: "" }, rejected: { csv: "", xlsx: "" } };
    const { rerender } = renderWithI18n(<ApprovePanel totals={previewPage().totals} approved={false} busy={false} links={links} onApprove={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve and generate file" }));
    rerender(<ApprovePanel totals={previewPage().totals} approved={false} busy links={links} onApprove={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Approve and generate file" })).toHaveAttribute("aria-busy", "true");
  });
});
