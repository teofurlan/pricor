import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiError } from "../../api/client";
import { renderWithI18n } from "../../../test/render";
import { ErrorBanner } from "./ErrorBanner";

describe("ErrorBanner supported-files link", () => {
  it.each(["unsupported_format", "unreadable_file", "file_too_large", "too_many_rows"])(
    "points %s to the page that explains which files Pricor can use",
    (code) => {
      renderWithI18n(<ErrorBanner error={new ApiError(422, code, "x")} />, "es");

      const link = screen.getByRole("link", { name: /Qué archivos puede usar Pricor/ });
      expect(link).toHaveAttribute("href", "/archivos/");
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    },
  );

  it("adds no link to an error the file does not cause", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(409, "no_accepted_rows", "x")} />, "es");

    expect(screen.queryByRole("link")).toBeNull();
  });
});

describe("ErrorBanner", () => {
  it("says what went wrong in Spanish instead of the server's English message", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(404, "session_not_found", "session 's1' does not exist")} />, "es");
    expect(screen.getByRole("alert")).toHaveTextContent("Esta importación ya no existe. Empezá una nueva.");
  });

  it("renders nothing without an error", () => {
    renderWithI18n(<ErrorBanner error={null} />);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("explains no_accepted_rows in plain words", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(409, "no_accepted_rows", "nothing")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No row passed the checks");
  });

  it("falls back to the server message for an unknown code", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(422, "unreadable_file", "The sheet is password protected")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("The sheet is password protected");
  });

  it("explains an unreachable server", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(0, "network_error", "x")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("couldn't connect to Pricor");
  });
});
