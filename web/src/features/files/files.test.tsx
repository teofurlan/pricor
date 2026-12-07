import { render, screen, waitFor } from "@testing-library/react";
import type { UploadLimits } from "../../shared/api/types";
import { I18nProvider } from "../../shared/i18n";
import { FilesContainer } from "./FilesContainer";
import { FilesLimits } from "./FilesLimits";
import { SupportedFilesLink } from "./SupportedFilesLink";

const LIMITS: UploadLimits = {
  extensions: [".csv", ".pdf", ".xls", ".xlsm", ".xlsx"],
  max_upload_bytes: 20 * 1024 * 1024,
  max_rows: 200_000,
  max_vision_pages: 20,
};

const inSpanish = (ui: React.ReactElement) => render(<I18nProvider initialLanguage="es">{ui}</I18nProvider>);

describe("FilesLimits", () => {
  it("lists the formats and the limits it was given", () => {
    inSpanish(<FilesLimits limits={LIMITS} />);

    expect(screen.getByText("Excel: .xls, .xlsm, .xlsx")).toBeInTheDocument();
    expect(screen.getByText("CSV: .csv")).toBeInTheDocument();
    expect(screen.getByText("PDF: .pdf")).toBeInTheDocument();
    expect(screen.getByText("Tamaño: hasta 20 MB por archivo.")).toBeInTheDocument();
    expect(screen.getByText("Filas: hasta 200.000 por hoja.")).toBeInTheDocument();
    expect(screen.getByText("PDF escaneado: hasta 20 páginas.")).toBeInTheDocument();
  });

  it("never announces a size above the real limit", () => {
    // 1.75 MiB: rounding to the nearest MB would promise 2 MB, more than the server accepts.
    inSpanish(<FilesLimits limits={{ ...LIMITS, max_upload_bytes: 1_835_008 }} />);

    expect(screen.getByText("Tamaño: hasta 1,7 MB por archivo.")).toBeInTheDocument();
  });

  it("shows only the formats, with no numbers, when the limits are unknown", () => {
    inSpanish(<FilesLimits limits={null} />);

    expect(screen.getByText("Excel")).toBeInTheDocument();
    expect(screen.getByText("CSV")).toBeInTheDocument();
    expect(screen.getByText("PDF")).toBeInTheDocument();
    expect(screen.queryByText(/hasta/)).toBeNull();
  });
});

describe("FilesContainer", () => {
  it("fills in the limits from GET /config", async () => {
    const config = vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false, upload_limits: LIMITS });
    inSpanish(<FilesContainer api={{ config }} />);

    expect(await screen.findByText("Tamaño: hasta 20 MB por archivo.")).toBeInTheDocument();
  });

  it("keeps the formats without numbers when /config fails", async () => {
    const config = vi.fn().mockRejectedValue(new Error("offline"));
    inSpanish(<FilesContainer api={{ config }} />);

    await waitFor(() => expect(config).toHaveBeenCalled());
    expect(screen.getByText("Excel")).toBeInTheDocument();
    expect(screen.queryByText(/hasta/)).toBeNull();
  });

  it("keeps the formats without numbers when /config has no upload_limits", async () => {
    const config = vi.fn().mockResolvedValue({ model_provider: "ollama", demo: false });
    inSpanish(<FilesContainer api={{ config }} />);

    await waitFor(() => expect(config).toHaveBeenCalled());
    expect(screen.queryByText(/hasta/)).toBeNull();
  });
});

describe("SupportedFilesLink", () => {
  it("opens the supported-files page in a new tab so an import in progress is kept", () => {
    inSpanish(<SupportedFilesLink />);

    const link = screen.getByRole("link", { name: /Qué archivos puede usar Pricor/ });
    expect(link).toHaveAttribute("href", "/archivos");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });
});
