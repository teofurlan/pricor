import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { MemoryCitation } from "./MemoryCitation";
import type { Memory } from "../../shared/api/types";

describe("MemoryCitation", () => {
  const memories: Memory[] = [{
    id: "m1",
    text: "Prices include VAT",
    supplier_name: "Acme",
    source: "user_note",
    created_at: "2026-10-18T10:00:00Z",
    updated_at: "2026-10-18T10:00:00Z",
  }];

  it("shows cited text and a deleted-memory fallback", () => {
    renderWithI18n(<MemoryCitation memoryIds={["m1", "gone"]} memories={memories} />);
    expect(screen.getByText("Based on your saved notes:")).toBeInTheDocument();
    expect(screen.getByText("Prices include VAT")).toBeInTheDocument();
    expect(screen.getByText("a note that was deleted")).toBeInTheDocument();
  });

  it("renders nothing for an old suggestion without memory ids", () => {
    const { container } = renderWithI18n(<MemoryCitation memoryIds={undefined} memories={memories} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("MemoryCitation note", () => {
  it("quotes the note only when the suggestion cites it", () => {
    const { rerender } = renderWithI18n(<MemoryCitation memories={[]} note="Precios en dólares" citesNote />, "es");
    expect(screen.getByText("Según su nota:")).toBeInTheDocument();
    expect(screen.getByText("Precios en dólares")).toBeInTheDocument();
    rerender(<MemoryCitation memories={[]} note="Precios en dólares" citesNote={false} />);
    expect(screen.queryByText("Según su nota:")).toBeNull();
    rerender(<MemoryCitation memories={[]} note="  " citesNote />);
    expect(screen.queryByText("Según su nota:")).toBeNull();
  });

  it("truncates a long note", () => {
    renderWithI18n(<MemoryCitation memories={[]} note={"palabra ".repeat(60)} citesNote />);
    const quoted = screen.getByText(/^palabra/);
    expect(quoted.textContent?.endsWith("…")).toBe(true);
    expect((quoted.textContent ?? "").length).toBeLessThan(200);
  });
});
