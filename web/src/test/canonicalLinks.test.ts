import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

/** Paths listed in the sitemap, which match each page's canonical URL (`/archivos/`). */
const PUBLIC_PATHS = Array.from(
  readFileSync("public/sitemap.xml", "utf8").matchAll(/<loc>(.*?)<\/loc>/g),
  ([, url]) => new URL(url).pathname,
).filter((path) => path !== "/");

const SOURCES = readdirSync("src", { recursive: true, encoding: "utf8" })
  .filter((path) => /\.(astro|tsx?)$/.test(path) && !/\.test\.tsx?$/.test(path))
  .map((path) => ({ path, source: readFileSync(join("src", path), "utf8") }));

describe("links to the public pages", () => {
  it.each(PUBLIC_PATHS)("point to the canonical %s, with its trailing slash", (path) => {
    expect(path).toMatch(/\/$/);
    const withoutSlash = new RegExp(`["'\`]${path.slice(0, -1)}["'\`?#]`);
    expect(SOURCES.filter(({ source }) => withoutSlash.test(source)).map((file) => file.path)).toEqual([]);
    expect(SOURCES.some(({ source }) => source.includes(`"${path}"`))).toBe(true);
  });
});
