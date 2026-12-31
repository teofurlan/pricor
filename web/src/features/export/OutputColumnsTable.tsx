import { isTextKey, useI18n, type TextKey } from "../../shared/i18n";
import type { OutputFormatColumn, OutputKind } from "../../shared/api/types";
import { confidenceLevel } from "../../shared/lib/confidence";
import { OUTPUT_KINDS } from "./outputKind";
import { ReorderHandle } from "./ReorderHandle";
import { useColumnReorder } from "./useColumnReorder";

/** A column as it is being edited. */
export interface Row {
  key: number;
  name: string;
  /** `field:<name>`, `empty` or `constant`. */
  kind: string;
  /** How the cell is written. */
  type: OutputKind;
  fixed: string;
  /** The template column this row came from; null for a column added by hand. */
  template: OutputFormatColumn | null;
}

/** The currency of the selling price; like the price, it can be chosen once a markup is set. */
const SELLING_PRICE_CURRENCY = "field:selling_price_currency";
const CORE_FIELDS = ["supplier_code", "description", "unit_cost_net", "currency"];

export const nameInputId = (idPrefix: string, key: number) => `${idPrefix}-name-${key}`;

interface Props {
  rows: Row[];
  /** What keeps each row from being saved, in row order. */
  problems: (TextKey | null)[];
  idPrefix: string;
  /** The product file's fields a column can take its value from. */
  fields: string[];
  /** A markup is stored, so the selling price can be chosen as a source. */
  markupSet: boolean;
  sellingPrice: string;
  busy: boolean;
  onName(row: Row, name: string): void;
  onFixed(row: Row, fixed: string): void;
  onType(row: Row, type: OutputKind): void;
  onSource(row: Row, kind: string): void;
  onMove(index: number, offset: number): void;
  onMoveTo(key: number, index: number): void;
  onRemove(row: Row): void;
}

/**
 * The columns of the products file, one row each, in file order. The explicit roles keep the table
 * semantics where narrow screens lay each row out as a card.
 */
export function OutputColumnsTable({ rows, problems, idPrefix, fields, markupSet, sellingPrice, busy, onName, onFixed, onType, onSource, onMove, onMoveTo, onRemove }: Props) {
  const { t } = useI18n();
  const reorder = useColumnReorder<HTMLTableSectionElement>(rows, onMoveTo);
  const helpId = `${idPrefix}-reorder-help`;
  const fieldLabel = (name: string) => {
    const key = `field.${name}`;
    return isTextKey(key) ? t(key) : name;
  };
  const options = (core: boolean) => fields
    .filter((field) => CORE_FIELDS.includes(field) === core)
    .map((field) => <option key={field} value={`field:${field}`}>{fieldLabel(field)}</option>);

  return (
    <>
    <p id={helpId} className="sr-only">{t("format.reorder.help")}</p>
    <p className="sr-only" aria-live="assertive">{reorder.announcement}</p>
    <table className="output-format__table" role="table" aria-label={t("format.columns")}>
      <thead role="rowgroup">
        <tr role="row">
          <th role="columnheader" scope="col">#</th>
          <th role="columnheader" scope="col">{t("format.nameLabel")}</th>
          <th role="columnheader" scope="col">{t("format.kindLabel")}</th>
          <th role="columnheader" scope="col">{t("format.sourceLabel")}</th>
          <th role="columnheader" scope="col"><span className="sr-only">{t("format.actions")}</span></th>
        </tr>
      </thead>
      <tbody role="rowgroup" ref={reorder.bodyRef}>
        {rows.map((row, index) => {
          const label = row.name.trim() || t("format.unnamed", { n: index + 1 });
          const issue = problems[index];
          const issueId = `${idPrefix}-issue-${row.key}`;
          return (
            <tr key={row.key} role="row" data-column-key={row.key} className={`output-format__column${reorder.activeKey === row.key ? " output-format__column--moving" : ""}`}>
              <td role="cell" className="output-format__position">
                <ReorderHandle label={label} describedBy={helpId} disabled={busy || rows.length < 2} {...reorder.handleProps(row, index)} />
                <span>{index + 1}</span>
              </td>
              <td role="cell" className="output-format__name-cell">
                <input
                  id={nameInputId(idPrefix, row.key)}
                  className="output-format__name"
                  aria-label={t("format.nameFor", { n: index + 1 })}
                  placeholder={t("format.namePlaceholder")}
                  value={row.name}
                  maxLength={100}
                  aria-invalid={issue === "format.error.name" || issue === "format.error.duplicate"}
                  aria-describedby={issue ? issueId : undefined}
                  onChange={(event) => onName(row, event.target.value)}
                />
                {row.template && (
                  <p className="output-format__meta">
                    {row.template.samples.length > 0 && <span className="cell__samples">{row.template.samples.join(", ")}</span>}
                    <span>
                      {row.template.proposal.proposed_by === "gemma"
                        ? t("format.confidence", { level: t(`confidence.${confidenceLevel(row.template.proposal.confidence)}`) })
                        : t("format.rule")}
                    </span>
                  </p>
                )}
                {issue && <p id={issueId} className="output-format__issue">{t(issue)}</p>}
              </td>
              <td role="cell" className="output-format__kind-cell">
                <span className="output-format__card-label" aria-hidden="true">{t("format.kindLabel")}</span>
                <select aria-label={t("format.kindFor", { name: label })} value={row.type} onChange={(event) => onType(row, event.target.value as OutputKind)}>
                  {OUTPUT_KINDS.map((type) => <option key={type} value={type}>{t(`format.kind.${type}`)}</option>)}
                </select>
              </td>
              <td role="cell" className="output-format__source-cell">
                <span className="output-format__card-label" aria-hidden="true">{t("format.sourceLabel")}</span>
                <select aria-label={t("format.sourceFor", { name: label })} value={row.kind} onChange={(event) => onSource(row, event.target.value)}>
                  <optgroup label={t("format.group.core")}>{options(true)}</optgroup>
                  <optgroup label={t("format.group.extra")}>
                    {options(false)}
                    {(markupSet || row.kind === sellingPrice) && <option value={sellingPrice}>{fieldLabel("selling_price")}</option>}
                    {!markupSet && row.kind !== sellingPrice && <option value={sellingPrice} disabled>{t("format.sellingPriceLocked")}</option>}
                    {(markupSet || row.kind === SELLING_PRICE_CURRENCY) && <option value={SELLING_PRICE_CURRENCY}>{fieldLabel("selling_price_currency")}</option>}
                  </optgroup>
                  <optgroup label={t("format.group.other")}>
                    <option value="empty">{t("format.empty")}</option>
                    <option value="constant">{t("format.fixed")}</option>
                  </optgroup>
                </select>
                {row.kind === "constant" && (
                  <input
                    aria-label={t("format.fixedFor", { name: label })}
                    value={row.fixed}
                    maxLength={200}
                    aria-invalid={issue === "format.error.fixed"}
                    onChange={(event) => onFixed(row, event.target.value)}
                  />
                )}
              </td>
              <td role="cell" className="output-format__keys-cell">
                <div className="output-format__keys">
                  <button type="button" className="icon-key" aria-label={t("format.moveUp", { name: label })} disabled={busy || index === 0} onClick={() => onMove(index, -1)}>↑</button>
                  <button type="button" className="icon-key" aria-label={t("format.moveDown", { name: label })} disabled={busy || index === rows.length - 1} onClick={() => onMove(index, 1)}>↓</button>
                  <button type="button" className="icon-key icon-key--danger" aria-label={t("format.removeColumn", { name: label })} disabled={busy} onClick={() => onRemove(row)}>×</button>
                </div>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
    </>
  );
}
