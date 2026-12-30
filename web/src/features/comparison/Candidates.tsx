import { useId, type ReactNode } from "react";
import type { ProductCandidate } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Badge } from "../../shared/ui/atoms/Badge";
import { FoundRow } from "./FoundRow";
import { unitKey } from "./units";
import { commentOf } from "./comments";
import type { Comments } from "./useCandidates";

interface Props {
  candidates: ProductCandidate[];
  comments: Comments;
  /** Whose row they were looked for with. */
  reference: string;
  renderKeys(row: ProductCandidate, describedBy: string): ReactNode;
}

/** Rows that may be the same product, by supplier, with what sets each one apart. */
export function Candidates({ candidates, comments, reference, renderKeys }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const suppliers = [...new Set(candidates.map(({ supplier }) => supplier))];

  /** The server writes a pack count as "50 u". */
  const list = (sizes: string[]) =>
    new Intl.ListFormat(language, { type: "unit" }).format(sizes.map((size) => {
      const pieces = /^(\S+) u$/.exec(size);
      return pieces ? `${pieces[1]} ${t(unitKey("piece", pieces[1]))}` : size;
    }));

  function differences({ differences: { product, candidate } }: ProductCandidate): string | null {
    const values = { supplier: reference, here: list(candidate), there: list(product) };
    if (candidate.length > 0 && product.length > 0) return t("comparison.add.differs.both", values);
    if (candidate.length > 0) return t("comparison.add.differs.here", values);
    return product.length > 0 ? t("comparison.add.differs.there", values) : null;
  }

  /** In the words of each description: the model only says which ones to compare. */
  const suggestion = (row: ProductCandidate) =>
    commentOf(comments, row)?.differences.map(({ kind, product, candidate }) =>
      t("comparison.add.model.differs", {
        kind: t(`comparison.add.model.kind.${kind}`), supplier: reference, here: candidate, there: product,
      })).join(" ");

  return suppliers.map((supplier) => (
    <div key={supplier} className="found-group">
      <h4>{supplier}</h4>
      <ul className="found-rows">
        {candidates.filter((row) => row.supplier === supplier).map((row) => {
          const descriptionId = `${id}-${row.cost.import_id}-${row.cost.row_number}`;
          const differs = differences(row);
          const suggested = suggestion(row);
          return (
            <li key={row.cost.row_number} className="found-row" aria-label={`${supplier}: ${row.cost.description}`}>
              <FoundRow row={row} supplierNamed descriptionId={descriptionId}>
                <p className="found-row__why">
                  <Badge tone={row.reasons.includes("barcode") ? "good" : "neutral"}>
                    {t(row.reasons.includes("barcode") ? "comparison.add.reason.barcode" : "comparison.add.reason.text")}
                  </Badge>
                  {differs && <span> {differs}</span>}
                </p>
                {suggested && (
                  <p className="found-row__why">
                    <Badge>{t("comparison.add.model.label")}</Badge> <span>{suggested}</span>
                  </p>
                )}
                {renderKeys(row, descriptionId)}
              </FoundRow>
            </li>
          );
        })}
      </ul>
    </div>
  ));
}
