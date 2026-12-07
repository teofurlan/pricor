import { readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { findViolations, type SourceFile } from "./boundaries";

const file = (path: string, source: string): SourceFile => ({ path, source });

describe("findViolations", () => {
  it("allows shared code to import other shared code and packages", () => {
    const files = [
      file("shared/ui/atoms/Button.tsx", 'import { useState } from "react";\nimport { TapeLoader } from "./TapeLoader";'),
      file("shared/api/client.ts", 'import { parse } from "../lib/csvDelimiter";'),
    ];
    expect(findViolations(files)).toEqual([]);
  });

  it("rejects shared code that imports a feature", () => {
    const files = [file("shared/ui/organisms/Banner.tsx", 'import { SupportedFilesLink } from "../../../features/files";')];
    expect(findViolations(files)).toEqual([
      "shared/ui/organisms/Banner.tsx imports features/files: shared/ code may only import shared/ code",
    ]);
  });

  it("rejects shared code that imports the app shell or legacy folders", () => {
    const files = [
      file("shared/lib/x.ts", 'import { App } from "../../app/App";'),
      file("shared/lib/y.ts", 'export { a } from "../../containers/ImportWizard";'),
    ];
    expect(findViolations(files)).toHaveLength(2);
  });

  it("lets shared tests, and only tests, use the test helpers", () => {
    const files = [
      file("shared/ui/organisms/Banner.test.tsx", 'import { renderWithI18n } from "../../../test/render";'),
      file("shared/ui/organisms/Banner.tsx", 'import { renderWithI18n } from "../../../test/render";'),
    ];
    expect(findViolations(files)).toEqual([
      "shared/ui/organisms/Banner.tsx imports test/render: shared/ code may only import shared/ code",
    ]);
  });

  it("allows importing a feature through its public index", () => {
    const files = [
      file("app/App.tsx", 'import { AuthIsland } from "../features/auth";'),
      file("components/organisms/ErrorBanner.tsx", 'import { isFileProblem } from "../../features/files/index";'),
    ];
    expect(findViolations(files)).toEqual([]);
  });

  it("rejects importing a feature's internals from outside the feature", () => {
    const files = [file("features/import/Upload.tsx", 'import { FilesLimits } from "../files/FilesLimits";')];
    expect(findViolations(files)).toEqual([
      "features/import/Upload.tsx imports features/files/FilesLimits: import features/files only through its index.ts",
    ]);
  });

  it("checks dynamic imports and vi.mock paths too", () => {
    const files = [
      file("app/App.tsx", 'const m = await import("../features/files/FilesLimits");'),
      file("app/App.test.tsx", 'vi.mock("../features/files/FilesContainer", () => ({}));'),
    ];
    expect(findViolations(files)).toHaveLength(2);
  });

  it("lets a feature import its own internals", () => {
    const files = [file("features/files/FilesContainer.tsx", 'import { FilesLimits } from "./FilesLimits";')];
    expect(findViolations(files)).toEqual([]);
  });

  it("lets Astro pages compose a feature's sections and stylesheets", () => {
    const files = [
      file("pages/index.astro", '---\nimport Hero from "../features/landing/Hero.astro";\nimport "../features/landing/landing.css";\n---\n<Hero />'),
    ];
    expect(findViolations(files)).toEqual([]);
  });

  it("makes Astro pages import a feature's TypeScript modules through its index", () => {
    const files = [
      file("pages/index.astro", '---\nimport { t } from "../features/landing/text";\n---\n<p>{t("x")}</p>'),
      file("pages/other.astro", '---\n---\n<script>\n  import { preloadApp } from "../features/landing/preload";\n</script>'),
    ];
    expect(findViolations(files)).toEqual([
      "pages/index.astro imports features/landing/text: import features/landing only through its index.ts",
      "pages/other.astro imports features/landing/preload: import features/landing only through its index.ts",
    ]);
  });

  it("checks dynamic imports in Astro template expressions", () => {
    const files = [
      file("features/files/Panel.astro", '---\n---\n<h1>{(await import("../landing/text")).t("x")}</h1>'),
      file("features/files/Other.astro", '---\n---\n<h1>{(await import("../landing")).t("x")}</h1>'),
    ];
    expect(findViolations(files)).toEqual([
      "features/files/Panel.astro imports features/landing/text: import features/landing only through its index.ts",
    ]);
  });

  it("ignores imports inside HTML comments of an Astro template", () => {
    const files = [file("features/files/Panel.astro", '---\n---\n<!-- {(await import("../landing/text")).t("x")} -->\n<p />')];
    expect(findViolations(files)).toEqual([]);
  });

  it("keeps script code that contains HTML comment markers in strings", () => {
    const script = 'const open = "<!--";\nimport { t } from "../landing/text";\nconst close = "-->";';
    const files = [file("features/files/Panel.astro", `---\n---\n<script>\n${script}\n</script>`)];
    expect(findViolations(files)).toEqual([
      "features/files/Panel.astro imports features/landing/text: import features/landing only through its index.ts",
    ]);
  });

  it("ignores a script that is inside an HTML comment", () => {
    const files = [file("features/files/Panel.astro", '---\n---\n<!-- <script>import { t } from "../landing/text";</script> -->')];
    expect(findViolations(files)).toEqual([]);
  });

  it("checks expressions in script attributes such as define:vars", () => {
    const tag = '<script define:vars={{ title: (await import("../landing/text")).t("x") }}>';
    const files = [file("features/files/Panel.astro", `---\n---\n${tag}\n  console.log(title);\n</script>`)];
    expect(findViolations(files)).toEqual([
      "features/files/Panel.astro imports features/landing/text: import features/landing only through its index.ts",
    ]);
  });

  it("rejects relative imports that leave src", () => {
    const files = [file("app/App.tsx", 'import { FilesLimits } from "../../src/features/files/FilesLimits";')];
    expect(findViolations(files)).toEqual([
      "app/App.tsx imports ../src/features/files/FilesLimits: relative imports may not leave src/",
    ]);
  });

  it("rejects Vite glob imports, whose targets the check cannot resolve", () => {
    const files = [
      file("app/App.tsx", 'const parts = import.meta.glob("../**/FilesLimits.tsx");'),
      file("shared/lib/all.ts", 'const auth = import.meta.glob("./index.ts", { base: "../../features/auth" });'),
    ];
    expect(findViolations(files)).toEqual([
      "app/App.tsx uses import.meta.glob: import each module explicitly so its boundary can be checked",
      "shared/lib/all.ts uses import.meta.glob: import each module explicitly so its boundary can be checked",
    ]);
  });

  it("detects an import with a comment between its tokens", () => {
    const files = [file("features/import/Upload.tsx", 'import { FilesLimits } from /* why */ "../files/FilesLimits";')];
    expect(findViolations(files)).toHaveLength(1);
  });

  it("ignores imports that only appear in comments or strings", () => {
    const files = [
      file(
        "features/import/Upload.tsx",
        '// import { FilesLimits } from "../files/FilesLimits";\n/* export * from "../files/FilesContainer"; */\nconst hint = \'import x from "../files/FilesLimits"\';',
      ),
    ];
    expect(findViolations(files)).toEqual([]);
  });
});

describe("web/src boundaries", () => {
  it("has no import that crosses a feature or shared boundary", () => {
    const root = join(process.cwd(), "src");
    expect(findViolations(readSources(root, root))).toEqual([]);
  });
});

function readSources(root: string, dir: string): SourceFile[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) return readSources(root, full);
    if (!/\.(ts|tsx|astro)$/.test(entry.name)) return [];
    return [file(relative(root, full).split(sep).join("/"), readFileSync(full, "utf8"))];
  });
}
