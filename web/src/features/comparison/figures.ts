import type { ComparedLine, Language } from "../../shared/api/types";
import { decimalMark, formatDecimalText } from "../../shared/lib/decimalText";

const DECIMAL = /^(-?)(\d+)(?:\.(\d+))?$/;

/**
 * A cost to read in a table: two decimals, or four below 0.1. The server sends up to 60 digits when a
 * pack does not divide exactly. Digits are rounded as text, half up, and never down to a false zero.
 */
export function roundedCost(cost: string, language: Language): string {
  const match = DECIMAL.exec(cost);
  if (!match) return cost;
  const [, sign, whole, fraction = ""] = match;
  const small = /^0+$/.test(whole) && /^0[0-9]*[1-9]/.test(fraction);
  const decimals = small ? 4 : 2;
  const digits = BigInt(whole + fraction.slice(0, decimals).padEnd(decimals, "0"));
  const rounded = digits + (Number(fraction[decimals] ?? "0") >= 5 ? 1n : 0n);
  if (rounded === 0n && /[1-9]/.test(fraction)) return formatDecimalText(cost, language);
  const text = rounded.toString().padStart(decimals + 1, "0");
  return formatDecimalText(`${sign}${text.slice(0, -decimals)}.${text.slice(-decimals)}`, language);
}

const isComparable = (line: ComparedLine) => line.blockers.length === 0 && line.comparable_cost !== null;

/** Comparable costs from low to high, then the suppliers that cannot be compared, as they came. */
export function sortedLines(lines: ComparedLine[]): ComparedLine[] {
  return [
    ...lines.filter(isComparable).sort((a, b) => Number(a.comparable_cost) - Number(b.comparable_cost)),
    ...lines.filter((line) => !isComparable(line)),
  ];
}

/** How much less the only cheapest supplier costs than the next one, or null without one. */
export function savingPercent(lines: ComparedLine[], cheapest: string[], language: Language): string | null {
  if (cheapest.length !== 1) return null;
  const [lowest, next] = sortedLines(lines).filter(isComparable).map((line) => Number(line.comparable_cost));
  if (next === undefined || next <= lowest) return null;
  const percent = ((next - lowest) / next) * 100;
  const shown = percent < 0.1 ? "<0.1" : percent.toFixed(1);
  return shown.replace(".", decimalMark(language));
}

/** "1.000" may be a thousand or one, and the server reads it as one. */
const THOUSANDS = /^[1-9]\d{0,2}[.,]\d{3}$/;
const QUANTITY = /^\d+(?:[.,]\d+)?$/;

export function parseQuantity(text: string): "valid" | "invalid" | "ambiguous" {
  const trimmed = text.trim();
  if (THOUSANDS.test(trimmed)) return "ambiguous";
  return QUANTITY.test(trimmed) && /[1-9]/.test(trimmed) ? "valid" : "invalid";
}
