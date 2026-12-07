import { posix } from "node:path";

/** A source file under `web/src`, with its path relative to `src` using forward slashes. */
export interface SourceFile {
  path: string;
  source: string;
}

// Relative specifiers in static and side-effect imports, re-exports, dynamic imports and Vitest mocks.
const SPECIFIER =
  /(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+|\bvi\.mock\(\s*|\bimportActual(?:<[^>]*>)?\(\s*)(["'])(\.{1,2}\/[^"']*)\1/g;

const FEATURE = /^features\/([^/]+)(?:\/(.+))?$/;
const PUBLIC_ENTRY = /^index(?:\.tsx?)?$/;

/**
 * Returns one message per import that breaks the frontend architecture rules in CONTRIBUTING.md:
 * `shared/` only imports `shared/`, and code outside `features/<name>` imports that feature only
 * through its `index.ts`. Astro pages may import a feature's `.astro` sections and stylesheets,
 * which cannot be re-exported from a TypeScript index.
 */
export function findViolations(files: SourceFile[]): string[] {
  const violations: string[] = [];
  for (const file of files) {
    for (const match of file.source.matchAll(SPECIFIER)) {
      const target = posix.normalize(posix.join(posix.dirname(file.path), match[2]));
      const message = checkImport(file.path, target);
      if (message) violations.push(`${file.path} imports ${target}: ${message}`);
    }
  }
  return violations;
}

function checkImport(importer: string, target: string): string | undefined {
  if (importer.startsWith("shared/")) {
    return target.startsWith("shared/") ? undefined : "shared/ code may only import shared/ code";
  }
  const feature = FEATURE.exec(target);
  if (!feature) return undefined;
  const [, name, rest] = feature;
  if (importer.startsWith(`features/${name}/`) || importer.startsWith("pages/")) return undefined;
  if (rest === undefined || PUBLIC_ENTRY.test(rest)) return undefined;
  return `import features/${name} only through its index.ts`;
}
