import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../../test/render";
import { NoticeList } from "./NoticeList";
import { ServerConfigProvider } from "../../api/serverConfig";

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
