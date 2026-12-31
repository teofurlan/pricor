import { useId, type ReactNode } from "react";
import type { ProductMatch } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { FoundRow } from "./FoundRow";

interface Props {
  rows: ProductMatch[];
  /** What can be done with a row, which `describedBy` names. */
  renderKeys(row: ProductMatch, describedBy: string): ReactNode;
}

/** The rows a search finds. One whose code is repeated cannot be compared, and says so. */
export function FoundRows({ rows, renderKeys }: Props) {
  const { t } = useI18n();
  const id = useId();
  return (
    <ul className="found-rows">
      {rows.map((row, index) => (
        <li key={`${row.cost.import_id}:${row.cost.row_number}`} className="found-row" aria-label={`${row.supplier}: ${row.cost.description}`}>
          <FoundRow row={row} descriptionId={`${id}-${index}`}>
            {row.repeated_code ? (
              <p className="found-row__why">{t("comparison.add.repeated", { code: row.supplier_code })}</p>
            ) : (
              renderKeys(row, `${id}-${index}`)
            )}
          </FoundRow>
        </li>
      ))}
    </ul>
  );
}
