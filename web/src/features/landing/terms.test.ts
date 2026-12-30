import { readFileSync } from "node:fs";
import { es } from "../../shared/i18n/es";

const read = (path: string) => readFileSync(`src/${path}`, "utf8");
const termsCopy = Object.entries(es)
  .filter(([key]) => key.startsWith("terms."))
  .map(([, text]) => text)
  .join("\n");

describe("the terms of use", () => {
  it("are published at /terminos/ and listed in the sitemap", () => {
    expect(read("pages/terminos.astro")).toContain("<Page ");
    expect(readFileSync("public/sitemap.xml", "utf8")).toContain("https://pricor.com.ar/terminos/");
  });

  it("say who offers Pricor, what it does not do and what it answers for", () => {
    for (const fact of ["Teo Javier Furlan", "Juan de Garay 1906", "No reemplaza tu sistema de gestión", "PDF escaneados", "dolo o culpa grave", "90 días", "leyes de la Argentina", "Apache 2.0"]) {
      expect(termsCopy).toContain(fact);
    }
  });

  it("link the privacy policy and the contact email", () => {
    const page = read("pages/terminos.astro");
    expect(page).toContain('"/privacidad/"');
    expect(page).toContain("CONTACT_EMAIL");
  });

  it.each([
    "features/landing/Footer.astro",
    "features/landing/Hero.astro",
    "shared/ui/molecules/PrivacyNotice.tsx",
  ])("are linked from %s", (path) => {
    expect(read(path)).toContain('"/terminos/"');
  });
});
