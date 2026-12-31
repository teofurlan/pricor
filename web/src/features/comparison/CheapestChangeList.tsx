import { useState } from "react";
import type { CheapestChange } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatDate } from "../../shared/lib/date";
import { formatInteger } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";
import { describeChange } from "./changes";

/** The rest is one press away, so what surrounds the list stays in sight. */
const FIRST = 5;

export interface CheapestChangeListProps {
  changes: CheapestChange[];
  labelledBy: string;
  /** Say which list made each change, when they come from several. */
  withSource?: boolean;
  onOpenProduct?(id: string): void;
}

/** One line per product: who is the cheapest supplier now, and what made it change. */
export function CheapestChangeList({ changes, labelledBy, withSource = false, onOpenProduct }: CheapestChangeListProps) {
  const { t, language } = useI18n();
  const [all, setAll] = useState(false);
  const shown = all ? changes : changes.slice(0, FIRST);
  return (
    <>
      <ul className="cheapest-changes" aria-labelledby={labelledBy}>
        {shown.map((change) => {
          const { product, supplier, listed_at: listedAt } = change;
          const { now, detail } = describeChange(change, t, language);
          const source = withSource ? t("comparison.change.source", { supplier, date: formatDate(listedAt) }) : null;
          return (
            <li key={product.id}>
              {onOpenProduct ? (
                <button type="button" className="compared-open" onClick={() => onOpenProduct(product.id)}>{product.name}</button>
              ) : (
                <strong>{product.name}</strong>
              )}
              <span>{now}</span>
              {(detail || source) && <small>{[detail, source].filter(Boolean).join(" ")}</small>}
            </li>
          );
        })}
      </ul>
      {shown.length < changes.length && (
        <Button variant="link" onClick={() => setAll(true)}>
          {t("report.showAll", { count: formatInteger(changes.length, language) })}
        </Button>
      )}
    </>
  );
}
