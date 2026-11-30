import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { DownloadList } from "./DownloadList";
import { CsvDelimiterControl } from "./CsvDelimiterControl";

beforeEach(() => localStorage.clear());
afterEach(() => localStorage.clear());

const links = {
  products: { csv: "/p.csv", xlsx: "/p.xlsx" },
  rejected: { csv: "/r.csv", xlsx: "/r.xlsx" },
};

describe("CsvDelimiterControl", () => {
  it("is a labelled radio group with the comma selected by default", () => {
    renderWithI18n(<CsvDelimiterControl />);
    const group = screen.getByRole("radiogroup", { name: "CSV separator" });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Comma (,)" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Semicolon (;)" })).not.toBeChecked();
  });

  it("is labelled in Spanish", () => {
    renderWithI18n(<CsvDelimiterControl />, "es");
    expect(screen.getByRole("radiogroup", { name: "Separador CSV" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Punto y coma (;)" })).toBeInTheDocument();
  });

  it("stores the choice and starts from it next time", async () => {
    const first = renderWithI18n(<CsvDelimiterControl />);
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    expect(screen.getByRole("radio", { name: "Semicolon (;)" })).toBeChecked();
    expect(localStorage.getItem("pricor.csvDelimiter")).toBe("semicolon");
    first.unmount();

    renderWithI18n(<CsvDelimiterControl />);
    expect(screen.getByRole("radio", { name: "Semicolon (;)" })).toBeChecked();
  });

  it("starts on the comma when the stored value is invalid", () => {
    localStorage.setItem("pricor.csvDelimiter", "pipe");
    renderWithI18n(<CsvDelimiterControl />);
    expect(screen.getByRole("radio", { name: "Comma (,)" })).toBeChecked();
  });

  it("keeps every control on the page in step", async () => {
    renderWithI18n(<><CsvDelimiterControl /><CsvDelimiterControl /></>);
    await userEvent.click(screen.getAllByRole("radio", { name: "Semicolon (;)" })[0]);
    expect(screen.getAllByRole("radio", { name: "Semicolon (;)" })[1]).toBeChecked();
  });
});

describe("DownloadList with the delimiter control", () => {
  it("offers the control next to the downloads and leaves the XLSX links alone", async () => {
    renderWithI18n(<DownloadList links={links} />);
    expect(screen.getByRole("radiogroup", { name: "CSV separator" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    expect(screen.getByRole("link", { name: "Products (XLSX)" })).toHaveAttribute("href", "/p.xlsx");
  });
});
