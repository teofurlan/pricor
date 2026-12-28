import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { NotAPriceListNotice } from "./NotAPriceListNotice";

describe("NotAPriceListNotice", () => {
  it("links to what a usable price list looks like, in a new tab", () => {
    const error = new ApiError(422, "not_a_price_list", "x", { verdict: "not_price_list", reasons: ["no_prices"] });
    renderWithI18n(<NotAPriceListNotice error={error} fileName="lista.csv" busy={false} onContinueAnyway={vi.fn()} />, "es");

    const link = screen.getByRole("link", { name: /Qué archivos puede usar Pricor/ });
    expect(link).toHaveAttribute("href", "/archivos/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });
});
