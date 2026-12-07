import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { en } from "./en";
import { es } from "./es";
import { I18nProvider, interpolate, useI18n } from "./index";

describe("dictionaries", () => {
  it("define the same keys in English and Spanish", () => {
    expect(Object.keys(es).sort()).toEqual(Object.keys(en).sort());
  });

  it("never leave a Spanish string empty", () => {
    const empty = Object.entries(es).filter(([, value]) => value.trim() === "");
    expect(empty).toEqual([]);
  });

  it("use the same placeholders in both languages", () => {
    const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();
    for (const key of Object.keys(en) as (keyof typeof en)[]) {
      expect(placeholders(es[key]), key).toEqual(placeholders(en[key]));
    }
  });
});

describe("interpolate", () => {
  it("fills named placeholders", () => {
    expect(interpolate("{a} of {b}", { a: 2, b: "5" })).toBe("2 of 5");
  });

  it("keeps an unknown placeholder visible instead of dropping it", () => {
    expect(interpolate("hello {name}", {})).toBe("hello {name}");
  });
});

function Probe() {
  const { t, language, setLanguage } = useI18n();
  return (
    <div>
      <p data-testid="lang">{language}</p>
      <p>{t("app.name")}</p>
      <button onClick={() => setLanguage(language === "en" ? "es" : "en")}>switch</button>
    </div>
  );
}

describe("I18nProvider", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("starts in Spanish and still switches the whole tree when asked explicitly", async () => {
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("es");
    expect(document.documentElement.lang).toBe("es");
    await userEvent.click(screen.getByRole("button", { name: "switch" }));
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
  });

  it.each(["es-AR", "en-US", "pt-BR"])("starts in Spanish when navigator.language is %s", (navigatorLanguage) => {
    vi.spyOn(navigator, "language", "get").mockReturnValue(navigatorLanguage);
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("es");
  });

  it("ignores a stored English choice", () => {
    localStorage.setItem("pricor.language", "en");
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("es");
  });

  it("keeps Spanish when storage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("storage blocked");
    });
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("es");
  });

  it("still honors an explicit initialLanguage so the English dictionary stays usable", () => {
    render(
      <I18nProvider initialLanguage="en">
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
  });
});
