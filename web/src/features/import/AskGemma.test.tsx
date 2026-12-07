import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../test/render";
import { AskGemma } from "./AskGemma";
import { ServerConfigProvider } from "../../shared/api/serverConfig";

describe("AskGemma", () => {
  it("shows local waiting text while pending by default", () => {
    renderWithI18n(<AskGemma thread={[]} pending={true} error={null} onAsk={vi.fn()} />);
    expect(screen.getByText("The assistant is checking the list. This can take up to a minute.")).toBeInTheDocument();
  });

  it("shows local waiting text in Spanish while pending by default", () => {
    renderWithI18n(<AskGemma thread={[]} pending={true} error={null} onAsk={vi.fn()} />, "es");
    expect(screen.getByText("El asistente está analizando la lista. Puede demorar hasta un minuto.")).toBeInTheDocument();
  });

  it("shows hosted waiting text while pending in hosted mode", () => {
    renderWithI18n(
      <ServerConfigProvider hosted={true}>
        <AskGemma thread={[]} pending={true} error={null} onAsk={vi.fn()} />
      </ServerConfigProvider>,
    );
    expect(screen.getByText("The assistant is checking the list. This can take up to a minute.")).toBeInTheDocument();
  });

  it("shows hosted waiting text in Spanish while pending in hosted mode", () => {
    renderWithI18n(
      <ServerConfigProvider hosted={true}>
        <AskGemma thread={[]} pending={true} error={null} onAsk={vi.fn()} />
      </ServerConfigProvider>,
      "es",
    );
    expect(screen.getByText("El asistente está analizando la lista. Puede demorar hasta un minuto.")).toBeInTheDocument();
  });
});
