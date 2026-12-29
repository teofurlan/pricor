import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { ServerConfig, UploadLimits } from "../../shared/api/types";
import { es } from "../../shared/i18n/es";
import { showScanLimit } from "./scanLimit";

const LIMITS: UploadLimits = { extensions: [".pdf"], max_upload_bytes: 1, max_rows: 1, max_vision_pages: 35 };

function setup() {
  const target = document.createElement("span");
  target.textContent = "Con límite";
  target.dataset.msgLimit = es["files.limits.visionPages"];
  return target;
}

const answering = (limits?: UploadLimits) => ({
  config: vi.fn().mockResolvedValue({ upload_limits: limits } as ServerConfig),
});

describe("showScanLimit", () => {
  it("shows the server's page limit with the words of the supported files page", async () => {
    const target = setup();
    await showScanLimit(target, answering(LIMITS));
    expect(target.textContent).toBe("PDF escaneado: hasta 35 páginas.");
  });

  it("keeps the text without a number when the server does not say or does not answer", async () => {
    const target = setup();
    await showScanLimit(target, answering(undefined));
    expect(target.textContent).toBe("Con límite");
    await showScanLimit(target, { config: vi.fn().mockRejectedValue(new Error("offline")) });
    expect(target.textContent).toBe("Con límite");
  });
});

describe("composer link to the supported files", () => {
  it("sits outside the label, so it never opens the file picker", () => {
    const hero = readFileSync(resolve(process.cwd(), "src/features/landing/Hero.astro"), "utf8");
    expect(hero).toContain('href="/archivos/"');
    for (const [label] of hero.matchAll(/<label[\s\S]*?<\/label>/g)) expect(label).not.toContain("href=");
  });
});
