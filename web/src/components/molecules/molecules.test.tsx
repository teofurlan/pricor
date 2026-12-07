import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../test/render";
import { NoticeList } from "../../shared/ui/molecules/NoticeList";
import { ProvenanceBadge } from "./ProvenanceBadge";
import { SuggestionBadge } from "./SuggestionBadge";
import { MemoryCitation } from "./MemoryCitation";
import { ServerConfigProvider } from "../../shared/api/serverConfig";
import type { Memory } from "../../shared/api/types";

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
});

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

describe("NoticeList", () => {
  it("renders nothing without notices", () => {
    const { container } = renderWithI18n(<NoticeList notices={[]} />);
    expect(container.querySelector("[role=status]")).toBeNull();
  });

  it("explains model_unavailable in plain words and keeps the server detail collapsed", () => {
    renderWithI18n(
      <NoticeList notices={[{ code: "model_unavailable", message: "connection refused", stage: "gemma" }]} />,
    );
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("Automatic assistant unavailable");
    expect(notice).toHaveTextContent("Show technical details");
    expect(notice).toHaveTextContent("connection refused");
  });

  it("explains a model notice in Spanish and keeps the error only as technical detail", () => {
    renderWithI18n(
      <NoticeList
        notices={[{ code: "model_unavailable", message: "stage 'gemma' could not classify columns (ModelUnavailableError): connection refused", stage: "gemma" }]}
      />,
      "es",
    );
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("Sin asistencia automática");
    expect(notice).toHaveTextContent("Ver detalle técnico");
    expect(notice).toHaveTextContent("La detección automática no pudo clasificar todas las columnas.");
    expect(notice).toHaveTextContent("Detalle técnico: gemma (ModelUnavailableError): connection refused");
    expect(notice).not.toHaveTextContent("could not classify columns");
  });

  it("shows other notices with the server message", () => {
    renderWithI18n(<NoticeList notices={[{ code: "other", message: "Something to know", stage: null }]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Something to know");
  });

  it("shows compact one-line version with title only when compact is true", () => {
    renderWithI18n(
      <NoticeList
        compact
        notices={[{ code: "model_unavailable", message: "stage 'gemma' could not classify columns (ModelUnavailableError): connection refused", stage: "gemma" }]}
      />,
      "es",
    );
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("Sin asistencia automática");
    expect(notice).not.toHaveTextContent("La detección automática no pudo clasificar todas las columnas.");
    expect(notice).not.toHaveTextContent("Detalle técnico");
    expect(notice).not.toHaveTextContent("Puede continuar normalmente");
  });

  it("uses stage-level title for another stage that was skipped or failed", () => {
    renderWithI18n(
      <ServerConfigProvider hosted={true}>
        <NoticeList
          compact
          notices={[{ code: "model_unavailable", message: "stage 'laya' was skipped: the 'laya' extra is not installed", stage: "laya" }]}
        />
      </ServerConfigProvider>,
      "es",
    );
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("Un paso automático no estuvo disponible");
    expect(notice).not.toHaveTextContent("Gemma");
  });

  it("uses assistant title when the plan advisor is the one that failed", () => {
    renderWithI18n(
      <ServerConfigProvider hosted={true}>
        <NoticeList
          compact
          notices={[{ code: "model_unavailable", message: "the plan advisor could not help (ModelTimeoutError): slow", stage: "advisor" }]}
        />
      </ServerConfigProvider>,
      "es",
    );
    expect(screen.getByRole("status")).toHaveTextContent("Sin asistencia automática");
  });

  it("shows hosted-aware title when hosted is true", () => {
    renderWithI18n(
      <ServerConfigProvider hosted={true}>
        <NoticeList notices={[{ code: "model_unavailable", message: "connection refused", stage: "gemma" }]} />
      </ServerConfigProvider>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Automatic assistant did not respond");
  });

  it("shows hosted-aware title in Spanish when hosted is true", () => {
    renderWithI18n(
      <ServerConfigProvider hosted={true}>
        <NoticeList notices={[{ code: "model_unavailable", message: "connection refused", stage: "gemma" }]} />
      </ServerConfigProvider>,
      "es",
    );
    expect(screen.getByRole("status")).toHaveTextContent("Sin asistencia automática");
  });

  it("shows pdf_vision_extracted warning in English, Spanish, and compact mode", () => {
    const pdfNotice = {
      code: "pdf_vision_extracted",
      message: "this PDF was read visually",
      stage: "pdf_vision",
    };

    const { unmount } = renderWithI18n(<NoticeList notices={[pdfNotice]} />);
    expect(screen.getByRole("status")).toHaveTextContent("PDF read visually");
    expect(screen.getByRole("status")).toHaveTextContent("Verify codes and prices carefully");
    unmount();

    renderWithI18n(<NoticeList compact notices={[pdfNotice]} />, "es");
    expect(screen.getByRole("status")).toHaveTextContent("PDF leído visualmente");
    expect(screen.getByRole("status")).toHaveTextContent("Revise los códigos y precios en la vista previa");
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
