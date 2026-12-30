import type { Language, PreviewPage } from "../../shared/api/types";
import { formatFigure } from "../../shared/lib/decimalText";

/** The final cost of each sampled row, matched by its number in the file; `null` where it has none. */
export function sampleCosts(rowNumbers: number[], items: PreviewPage["items"], language: Language): Array<string | null> {
  const records = new Map(items.map((item) => [item.row_number, item.record]));
  return rowNumbers.map((rowNumber) => {
    const record = records.get(rowNumber);
    return record?.unit_cost_net ? formatFigure(`${record.unit_cost_net} ${record.currency ?? ""}`.trim(), language) : null;
  });
}
