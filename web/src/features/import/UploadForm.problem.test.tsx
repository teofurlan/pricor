import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { UploadForm } from "./UploadForm";

async function chooseWithSheetFailure(failure: unknown) {
  renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onInspectSheets={vi.fn().mockRejectedValue(failure)} />, "es");
  await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), new File(["hola"], "notas.csv"));
}

describe("UploadForm file problem", () => {
  it("links to the supported-files page when the file itself cannot be used", async () => {
    await chooseWithSheetFailure(new ApiError(415, "unsupported_format", "unsupported"));

    const link = await screen.findByRole("link", { name: "Qué archivos puede usar Pricor" });
    expect(link).toHaveAttribute("href", "/archivos/");
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("shows no link when the failure is not about the file", async () => {
    await chooseWithSheetFailure(new ApiError(503, "model_unavailable", "busy"));

    expect(await screen.findByText(/No se pudo leer/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Qué archivos puede usar Pricor" })).not.toBeInTheDocument();
  });
});
