import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { DownloadList } from "./DownloadList";

beforeEach(() => localStorage.clear());
afterEach(() => localStorage.clear());

const links = {
  products: { csv: "/p.csv", xlsx: "/p.xlsx" },
  rejected: { csv: "/r.csv", xlsx: "/r.xlsx" },
};

describe("DownloadList with the delimiter control", () => {
  it("offers the control next to the downloads and leaves the XLSX links alone", async () => {
    renderWithI18n(<DownloadList links={links} />);
    expect(screen.getByRole("radiogroup", { name: "CSV separator" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    expect(screen.getByRole("link", { name: "Products (XLSX)" })).toHaveAttribute("href", "/p.xlsx");
  });
});
