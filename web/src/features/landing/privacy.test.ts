import { readFileSync } from "node:fs";
import { es } from "../../shared/i18n/es";
import { CONTACT_EMAIL } from "../../shared/contact";

const read = (path: string) => readFileSync(`src/${path}`, "utf8");
const privacyCopy = Object.entries(es)
  .filter(([key]) => key.startsWith("privacy."))
  .map(([, text]) => text)
  .join("\n");

describe("the privacy policy", () => {
  it("is published at /privacidad/ and listed in the sitemap", () => {
    expect(read("pages/privacidad.astro")).toContain("<Page ");
    expect(readFileSync("public/sitemap.xml", "utf8")).toContain("https://pricor.com.ar/privacidad/");
  });

  it("names who is responsible, how to reach them and who receives the data", () => {
    for (const fact of ["Teo Javier Furlan", "Juan de Garay 1906", "Villa Ocampo, Santa Fe", "OpenRouter", "Azure", "Google Cloud", "Cloudflare", "Gmail", "Resend", "30 días", "90 días", "7 días", "25.326"]) {
      expect(privacyCopy).toContain(fact);
    }
    expect(read("pages/privacidad.astro")).toContain("CONTACT_EMAIL");
    expect(CONTACT_EMAIL).toBe("contacto@pricor.com.ar");
  });

  it.each([
    "features/landing/Footer.astro",
    "features/landing/Hero.astro",
    "shared/ui/molecules/PrivacyNotice.tsx",
  ])("is linked from %s", (path) => {
    expect(read(path)).toContain('"/privacidad/"');
  });

  it.each([
    "features/import/UploadForm.tsx",
    "features/store-update/StoreFileSlot.tsx",
    "features/export/OutputFormatPanel.tsx",
    "features/auth/AuthView.tsx",
  ])("is offered before data is sent from %s", (path) => {
    expect(read(path)).toContain("<PrivacyNotice ");
  });

  it("says on the landing where the list goes and how long it is kept", () => {
    expect(es["landing.composer.privacy"]).toMatch(/servidores de Pricor/);
    expect(es["landing.composer.privacy"]).toMatch(/90 días/);
    expect(read("features/landing/Hero.astro")).toContain("landing.composer.privacy");
  });
});
