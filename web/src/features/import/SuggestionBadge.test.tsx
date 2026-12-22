import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { SuggestionBadge } from "./SuggestionBadge";

describe("SuggestionBadge", () => {
  const suggestion = { suggested_by: "gemma", option: "yes", confidence: 0.6, calibrated: false, evidence: [] };

  it("puts an automatic suggestion in plain words", () => {
    renderWithI18n(<SuggestionBadge suggestion={suggestion} />);
    expect(screen.getByText("Automatic suggestion · medium confidence")).toHaveAttribute("title", "Suggested automatically, medium confidence (60%). Check it before accepting.");
  });

  it("treats the server label 'model', the only advisor behind it", () => {
    renderWithI18n(<SuggestionBadge suggestion={{ ...suggestion, suggested_by: "model", confidence: 0.4 }} />);
    expect(screen.getByText("Automatic suggestion · low confidence")).toHaveAttribute("title", "Suggested automatically, low confidence (40%). Check it before accepting.");
  });

  it("labels a value read from the file as detected, with no model confidence", () => {
    renderWithI18n(
      <SuggestionBadge suggestion={{ ...suggestion, suggested_by: "detected", confidence: 1, calibrated: true }} />,
    );
    expect(screen.getByText("DETECTED · confirm or change")).toBeInTheDocument();
  });

  it("drops the warning once the confidence is calibrated", () => {
    renderWithI18n(<SuggestionBadge suggestion={{ ...suggestion, calibrated: true }} />);
    expect(screen.getByText("Automatic suggestion · medium confidence")).toHaveAttribute("title", "Suggested automatically, medium confidence (60%).");
  });

  it("labels a pre-filled note suggestion as coming from the user's note", () => {
    const noteSuggestion = { ...suggestion, suggested_by: "note", cites_note: true };
    const { unmount } = renderWithI18n(<SuggestionBadge suggestion={noteSuggestion} />, "es");
    expect(screen.getByText("De tu nota")).toBeInTheDocument();
    unmount();
    renderWithI18n(<SuggestionBadge suggestion={noteSuggestion} />, "en");
    expect(screen.getByText("From your note")).toBeInTheDocument();
  });
});
