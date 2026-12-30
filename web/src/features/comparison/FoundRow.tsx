import type { ReactNode } from "react";
import type { FoundProduct } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatDate } from "../../shared/lib/date";
import { roundedCost } from "./figures";

interface Props {
  row: FoundProduct;
  /** A heading above already names the supplier. */
  supplierNamed?: boolean;
  /** Says which description a key is about. */
  descriptionId?: string;
  children?: ReactNode;
}

/** A row of a list as its supplier wrote it, with what can be done with it. */
export function FoundRow({ row, supplierNamed = false, descriptionId, children }: Props) {
  const { t, language } = useI18n();
  const { cost } = row;
  return (
    <>
      <p id={descriptionId} className="found-row__description">{cost.description}</p>
      <p className="found-row__cost">
        <span className="compared-line__figure">{roundedCost(cost.unit_cost_net, language)}</span> {cost.currency}
      </p>
      <p className="found-row__source">
        {!supplierNamed && `${row.supplier} · `}{row.supplier_code} · {t("comparison.listOf", { date: formatDate(cost.listed_at) })} ·{" "}
        {cost.file_name
          ? t("comparison.fileRow", { file: cost.file_name, row: cost.row_number })
          : t("comparison.row", { row: cost.row_number })}
      </p>
      {children}
    </>
  );
}
