import { posix } from "node:path";
import ts from "typescript";

/** A source file under `web/src`, with its path relative to `src` using forward slashes. */
export interface SourceFile {
  path: string;
  source: string;
}

const FEATURE = /^features\/([^/]+)(?:\/(.+))?$/;
const PUBLIC_ENTRY = /^index(?:\.tsx?)?$/;
// What an Astro page may import from a feature directly: sections and stylesheets have no TypeScript index.
const PAGE_ASSET = /\.(?:astro|css)$/;
const TEST_FILE = /\.test\.tsx?$/;
// Marker for an `import.meta.glob` call; no real module specifier looks like this.
const VITE_GLOB = "import.meta.glob";
const VITEST_MODULE_CALLS = new Set(["mock", "doMock", "unmock", "importActual", "importMock"]);

/**
 * Returns one message per import that breaks the frontend architecture rules in CONTRIBUTING.md:
 * `shared/` only imports `shared/`, and code outside `features/<name>` imports that feature only
 * through its `index.ts`. Astro pages may import a feature's `.astro` sections and stylesheets,
 * which cannot be re-exported from a TypeScript index.
 */
export function findViolations(files: SourceFile[]): string[] {
  const violations: string[] = [];
  for (const file of files) {
    for (const specifier of moduleSpecifiers(file)) {
      if (specifier === VITE_GLOB) {
        violations.push(`${file.path} uses import.meta.glob: import each module explicitly so its boundary can be checked`);
        continue;
      }
      if (!specifier.startsWith("./") && !specifier.startsWith("../")) continue;
      const target = posix.normalize(posix.join(posix.dirname(file.path), specifier));
      const message = checkImport(file.path, target);
      if (message) violations.push(`${file.path} imports ${target}: ${message}`);
    }
  }
  return violations;
}

function checkImport(importer: string, target: string): string | undefined {
  // A path that climbs out of src and back in would hide which folder it really reaches.
  if (target === ".." || target.startsWith("../")) return "relative imports may not leave src/";
  if (importer.startsWith("shared/")) {
    if (target.startsWith("shared/")) return undefined;
    // Test helpers are not shipped code, so shared tests may use them like any other test.
    if (TEST_FILE.test(importer) && target.startsWith("test/")) return undefined;
    return "shared/ code may only import shared/ code";
  }
  const feature = FEATURE.exec(target);
  if (!feature) return undefined;
  const [, name, rest] = feature;
  if (importer.startsWith(`features/${name}/`)) return undefined;
  if (rest === undefined || PUBLIC_ENTRY.test(rest)) return undefined;
  if (importer.startsWith("pages/") && PAGE_ASSET.test(rest)) return undefined;
  return `import features/${name} only through its index.ts`;
}

/** Module specifiers the file really imports, found by the TypeScript parser so comments and strings never count. */
function moduleSpecifiers(file: SourceFile): string[] {
  const chunks = file.path.endsWith(".astro")
    ? astroChunks(file.source)
    : [{ text: file.source, kind: file.path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS }];
  const found: string[] = [];
  for (const chunk of chunks) {
    collect(ts.createSourceFile(file.path, chunk.text, ts.ScriptTarget.Latest, false, chunk.kind), found);
  }
  return found;
}

/**
 * The parts of an Astro file that can import: the frontmatter, each `<script>` body, and the
 * template, whose `{...}` expressions are JavaScript (parsed as TSX, so plain text never counts).
 */
function astroChunks(source: string): { text: string; kind: ts.ScriptKind }[] {
  const chunks: { text: string; kind: ts.ScriptKind }[] = [];
  const frontmatter = /^\s*---\r?\n([\s\S]*?)\r?\n---/.exec(source);
  if (frontmatter) chunks.push({ text: frontmatter[1], kind: ts.ScriptKind.TS });
  const template = frontmatter ? source.slice(frontmatter[0].length) : source;
  // Walk the template in order: whichever opens first wins, so an HTML comment hides what it
  // wraps, and a script keeps its own text even when its strings contain `<!--` or `-->`.
  // The script's opening tag stays in the markup, so attribute expressions like `define:vars` are checked.
  const markup: string[] = [];
  const token = /<!--[\s\S]*?(?:-->|$)|(<script\b[^>]*>)([\s\S]*?)(?:<\/script>|$)/g;
  let last = 0;
  for (const match of template.matchAll(token)) {
    markup.push(template.slice(last, match.index));
    if (match[1] !== undefined) {
      markup.push(`${match[1]}</script>`);
      chunks.push({ text: match[2], kind: ts.ScriptKind.TS });
    }
    last = match.index + match[0].length;
  }
  markup.push(template.slice(last));
  chunks.push({ text: markup.join(""), kind: ts.ScriptKind.TSX });
  return chunks;
}

function collect(node: ts.Node, found: string[]): void {
  if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier) {
    if (ts.isStringLiteral(node.moduleSpecifier)) found.push(node.moduleSpecifier.text);
  } else if (ts.isImportTypeNode(node)) {
    const argument = node.argument;
    if (ts.isLiteralTypeNode(argument) && ts.isStringLiteral(argument.literal)) found.push(argument.literal.text);
  } else if (ts.isCallExpression(node) && loadsModule(node.expression)) {
    const [first] = node.arguments;
    if (first && ts.isStringLiteralLike(first)) found.push(first.text);
  } else if (ts.isCallExpression(node) && isViteGlob(node.expression)) {
    // Which files a glob reaches depends on its patterns, `base` option and the disk, so it is reported as is.
    found.push(VITE_GLOB);
  }
  ts.forEachChild(node, (child) => collect(child, found));
}

/** `import("...")` and Vitest's `vi.mock("...")`-style calls, whose first argument is a module path. */
function loadsModule(callee: ts.Expression): boolean {
  if (callee.kind === ts.SyntaxKind.ImportKeyword) return true;
  return (
    ts.isPropertyAccessExpression(callee) &&
    ts.isIdentifier(callee.expression) &&
    callee.expression.text === "vi" &&
    VITEST_MODULE_CALLS.has(callee.name.text)
  );
}

/** `import.meta.glob(...)`. */
function isViteGlob(callee: ts.Expression): boolean {
  return (
    ts.isPropertyAccessExpression(callee) &&
    ts.isMetaProperty(callee.expression) &&
    callee.expression.keywordToken === ts.SyntaxKind.ImportKeyword &&
    callee.name.text === "glob"
  );
}
