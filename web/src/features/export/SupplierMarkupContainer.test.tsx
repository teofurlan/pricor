import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import type { SupplierMarkup } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { SupplierMarkupContainer } from "./SupplierMarkupContainer";

const stored = (own: string | null): SupplierMarkup => ({ supplier: "Norte", markup_percent: own, store_markup_percent: "30" });

function setup(own: string | null, language: "en" | "es" = "en") {
  const api = {
    getSupplierMarkup: vi.fn().mockResolvedValue(stored(own)),
    setSupplierMarkup: vi.fn((_: string, percent: string | null) => Promise.resolve(stored(percent?.replace(",", ".") ?? null))),
  };
  const onEditing = vi.fn();
  renderWithI18n(<SupplierMarkupContainer api={api} supplier="Norte" storeMarkup="30" onEditing={onEditing} />, language);
  return { api, onEditing };
}

describe("SupplierMarkupContainer", () => {
  it("shows the store-wide markup and saves one for the supplier", async () => {
    const { api, onEditing } = setup(null);
    expect(await screen.findByText("Markup: 30%, the store-wide one")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Use another for this supplier" }));
    expect(onEditing).toHaveBeenLastCalledWith(true);
    const input = screen.getByLabelText("Markup on cost for Norte (%)");
    expect(input).toHaveFocus();
    expect(screen.getByRole("button", { name: "Save markup" })).toBeDisabled();
    await userEvent.type(input, "45,5{Enter}");
    expect(api.setSupplierMarkup).toHaveBeenCalledWith("Norte", "45,5");
    expect(await screen.findByText("Markup for Norte: 45.5%")).toBeInTheDocument();
    expect(onEditing).toHaveBeenLastCalledWith(false);
  });

  it("goes back to the store-wide markup", async () => {
    const { api } = setup("45");
    await userEvent.click(await screen.findByRole("button", { name: "Go back to 30%" }));
    expect(api.setSupplierMarkup).toHaveBeenCalledWith("Norte", null);
    expect(await screen.findByText("Markup: 30%, the store-wide one")).toBeInTheDocument();
  });

  it("refuses an invalid percentage and cancels without saving", async () => {
    const { api, onEditing } = setup("45");
    await userEvent.click(await screen.findByRole("button", { name: "Change markup" }));
    const input = screen.getByLabelText("Markup on cost for Norte (%)");
    expect(input).toHaveValue("45");
    await userEvent.clear(input);
    await userEvent.type(input, "1001{Enter}");
    expect(input).toBeInvalid();
    expect(input).toHaveAccessibleDescription("Type a percentage above 0 and up to 1000.");
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("Markup for Norte: 45%")).toBeInTheDocument();
    expect(onEditing).toHaveBeenLastCalledWith(false);
    expect(api.setSupplierMarkup).not.toHaveBeenCalled();
  });

  it("keeps what was typed when saving fails", async () => {
    const { api } = setup(null);
    api.setSupplierMarkup.mockRejectedValueOnce(new ApiError(0, "network_error", "The Pricor server cannot be reached."));
    await userEvent.click(await screen.findByRole("button", { name: "Use another for this supplier" }));
    await userEvent.type(screen.getByLabelText("Markup on cost for Norte (%)"), "45{Enter}");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByLabelText("Markup on cost for Norte (%)")).toHaveValue("45");
  });

  it("writes the percentage with a Spanish comma", async () => {
    setup("45.5", "es");
    expect(await screen.findByText("Ganancia para Norte: 45,5 %")).toBeInTheDocument();
  });
});
