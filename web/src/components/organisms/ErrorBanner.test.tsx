import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiError } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { ErrorBanner } from "./ErrorBanner";

describe("ErrorBanner supported-files link", () => {
  it.each(["unsupported_format", "unreadable_file", "file_too_large", "too_many_rows"])(
    "points %s to the page that explains which files Pricor can use",
    (code) => {
      renderWithI18n(<ErrorBanner error={new ApiError(422, code, "x")} />, "es");

      const link = screen.getByRole("link", { name: /Qué archivos puede usar Pricor/ });
      expect(link).toHaveAttribute("href", "/archivos");
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    },
  );

  it("adds no link to an error the file does not cause", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(409, "no_accepted_rows", "x")} />, "es");

    expect(screen.queryByRole("link")).toBeNull();
  });
});
