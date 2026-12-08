import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderWithI18n } from "../../../test/render";
import { LanguageToggle } from "./LanguageToggle";

describe("LanguageToggle", () => {
  it("switches the interface language", async () => {
    renderWithI18n(<LanguageToggle />);
    expect(screen.getByRole("button", { name: "EN" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "ES" }));
    expect(screen.getByRole("button", { name: "ES" })).toHaveAttribute("aria-pressed", "true");
    expect(document.documentElement.lang).toBe("es");
  });

  it("stores the user choice in localStorage", async () => {
    localStorage.clear();
    renderWithI18n(<LanguageToggle />);
    await userEvent.click(screen.getByRole("button", { name: "ES" }));
    expect(localStorage.getItem("pricor.language")).toBe("es");
    await userEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(localStorage.getItem("pricor.language")).toBe("en");
  });
});
