import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { ProvenanceBadge } from "./ProvenanceBadge";

describe("ProvenanceBadge", () => {
  it.each([
    ["heuristics", "Automatic detection"],
    ["gemma", "Automatic suggestion"],
    ["user", "YOU"],
    ["saved_plan", "Saved plan"],
  ])("names who decided: %s", (decidedBy, label) => {
    renderWithI18n(<ProvenanceBadge decidedBy={decidedBy} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("asks for a choice while nobody has decided", () => {
    renderWithI18n(<ProvenanceBadge decidedBy={null} />);
    expect(screen.getByText("Needs your choice")).toBeInTheDocument();
  });

  it("shows an unknown stage under its own name instead of hiding it", () => {
    renderWithI18n(<ProvenanceBadge decidedBy="laya" />);
    expect(screen.getByText("laya")).toBeInTheDocument();
  });
});
