import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(join("src", "styles.css"), "utf8");

function px(value: string): number {
  const match = value.trim().match(/^([\d.]+)(px|rem)$/);
  if (!match) throw new Error(`unexpected length: ${value}`);
  const n = Number(match[1]);
  return match[2] === "rem" ? n * 16 : n;
}

function pct(selector: string): number {
  const match = css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\{[^}]*width:\\s*([\\d.]+)%`));
  if (!match) throw new Error(`missing percentage width for ${selector}`);
  return Number(match[1]);
}

describe("Tiendanube and price-report layout around 1024 px", () => {
  it("stacks .report__overview by container width so the right column stays readable with the sidebar open at 1024 px", () => {
    // At 1024 px with the 15 rem (240 px) sidebar and 48 px horizontal .main padding,
    // the panel is 688 px wide.
    const reportInnerAt1024 = 1024 - 240 - 96;

    const reportRule = css.match(/\.report\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(reportRule).toMatch(/container-type:\s*inline-size/);

    const toolsRule = css.match(/\.report__tools\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(toolsRule).toMatch(/min-width:\s*0/);

    // Match the @container block whose own rules stack .report__overview (do not cross earlier @container blocks).
    const containerBlocks = Array.from(
      css.matchAll(/@container\s*\(max-width:\s*([\d.]+(?:px|rem))\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}/g),
    );
    const stackQuery = containerBlocks.find(([, , body]) =>
      /\.report__overview\s*\{[^}]*grid-template-columns:\s*(?:1fr|minmax\(0,\s*1fr\))/.test(body),
    );
    expect(stackQuery).toBeDefined();
    const stackAt = px(stackQuery![1]);
    expect(stackAt).toBeGreaterThanOrEqual(reportInnerAt1024);

    // Above the stack threshold, left column + gap must leave >= 300 px for the right column.
    const overviewRule = css.match(/\.report__overview\s*\{([^}]*)\}/)?.[1] ?? "";
    const leftMax = overviewRule.match(/grid-template-columns:\s*minmax\(0,\s*([\d.]+(?:px|rem))\)/)?.[1];
    const gap = overviewRule.match(/gap:\s*([\d.]+(?:px|rem))/)?.[1];
    expect(leftMax).toBeDefined();
    expect(gap).toBeDefined();
    const rightMinSideBySide = stackAt - px(leftMax!) - px(gap!);
    expect(rightMinSideBySide).toBeGreaterThanOrEqual(300);
  });

  it("leaves usable width for the rightmost notes column of .table--store at its minimum width", () => {
    const minWidth = css.match(/\.table--store\s*\{[^}]*min-width:\s*([\d.]+(?:px|rem))/)?.[1];
    const includeWidth = css.match(/\.table--store\s+\.col--include\s*\{[^}]*width:\s*([\d.]+(?:px|rem))/)?.[1];
    expect(minWidth).toBeDefined();
    expect(includeWidth).toBeDefined();

    const tableMin = px(minWidth!);
    const fixedPct =
      pct(".table--store .col--code") +
      pct(".table--store .col--product") +
      pct(".table--store .col--price") * 2 +
      pct(".table--store .col--percent");
    const notesWidth = tableMin - px(includeWidth!) - (tableMin * fixedPct) / 100;
    expect(notesWidth).toBeGreaterThanOrEqual(160);
  });
});
