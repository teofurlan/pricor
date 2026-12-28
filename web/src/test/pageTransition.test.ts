import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const RULE = /@view-transition\s*\{\s*navigation:\s*auto;?\s*\}/;
const read = (path: string) => readFileSync(join("src", path), "utf8");

describe("the cross-fade between pages", () => {
  it("is switched on inline in the head that every page shares", () => {
    const head = read("layouts/Page.astro").split("</head>")[0];
    const inlineStyles = Array.from(head.matchAll(/<style is:inline>([\s\S]*?)<\/style>/g), ([, css]) => css);
    expect(inlineStyles.some((css) => RULE.test(css))).toBe(true);

    const pages = readdirSync("src/pages").filter((name) => name.endsWith(".astro"));
    expect(pages.filter((name) => !read(join("pages", name)).includes("<Page "))).toEqual([]);
  });

  it("is not left to a stylesheet, which the browser can read too late", () => {
    const sheets = readdirSync("src", { recursive: true, encoding: "utf8" }).filter((path) => path.endsWith(".css"));
    expect(sheets.filter((path) => RULE.test(read(path)))).toEqual([]);
  });
});
