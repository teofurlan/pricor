import { render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { SupportedFilesLink } from "./SupportedFilesLink";

const inSpanish = (ui: React.ReactElement) => render(<I18nProvider initialLanguage="es">{ui}</I18nProvider>);

describe("SupportedFilesLink", () => {
  it("opens the supported-files page in a new tab so an import in progress is kept", () => {
    inSpanish(<SupportedFilesLink />);

    const link = screen.getByRole("link", { name: /Qué archivos puede usar Pricor/ });
    expect(link).toHaveAttribute("href", "/archivos/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });
});
