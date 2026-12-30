import type { ComparisonUnit } from "../../shared/api/types";
import type { TextKey } from "../../shared/i18n";

export const UNITS: ComparisonUnit[] = ["piece", "m", "cm", "mm", "m2", "kg", "g", "l", "ml"];

/** The unit a cost is compared in, as the server converts it (`supplier_comparison.py`). */
const BASE: Partial<Record<ComparisonUnit, ComparisonUnit>> = { cm: "m", mm: "m", g: "kg", ml: "l" };

/** "per unit", "per metre": what a cost per unit of this kind is called. */
export const perUnitKey = (unit: ComparisonUnit): TextKey => `comparison.per.${BASE[unit] ?? unit}` as TextKey;

/** The unit after a quantity: "1 unit", "50 units", "20 m". */
export function unitKey(unit: ComparisonUnit, quantity: string): TextKey {
  if (unit !== "piece") return `comparison.unit.${unit}` as TextKey;
  return Number(quantity) === 1 ? "comparison.unit.piece.one" : "comparison.unit.piece.other";
}
