import type { PriceReport } from "../../shared/api/types";

/** Mean of the rounded percentages of the products that went up, to one decimal ("7.5"); null when none carries a percentage. */
export function averageIncrease(report: PriceReport): string | null {
  const values = report.increases
    .map((item) => (item.change_pct === null ? Number.NaN : Number.parseFloat(item.change_pct)))
    .filter((value) => Number.isFinite(value));
  if (values.length === 0) return null;
  return (values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(1);
}
