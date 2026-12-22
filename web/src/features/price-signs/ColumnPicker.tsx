import { useId } from "react";
import { useI18n, type TextKey } from "../../shared/i18n";
import { cellText, columnCount, type Columns, type Guess, type Table } from "./table";

const FIELDS: readonly { field: keyof Columns; label: TextKey; optional: boolean }[] = [
  { field: "name", label: "signs.columns.name", optional: false },
  { field: "price", label: "signs.columns.price", optional: false },
  { field: "oldPrice", label: "signs.columns.oldPrice", optional: true },
  { field: "code", label: "signs.columns.code", optional: true },
];

interface Props {
  table: Table;
  guess: Guess;
  onChange(columns: Columns): void;
}

/** Which column holds what. Each option shows the title and a sample, so letters alone never decide. */
export function ColumnPicker({ table, guess, onChange }: Props) {
  const { t } = useI18n();
  const id = useId();
  const rows = table.slice(guess.header + 1, guess.header + 30);
  const options = Array.from({ length: columnCount(table) }, (_, column) => {
    const title = guess.header >= 0 ? cellText(table[guess.header][column]) : "";
    const sample = rows.map((row) => cellText(row[column])).find(Boolean) ?? "";
    return { column, title: title || t("signs.columns.untitled", { n: column + 1 }), sample: sample.slice(0, 28) };
  }).filter(({ title, sample, column }) => sample || Object.values(guess.columns).includes(column) || !title);

  return (
    <div className="signs-columns">
      {FIELDS.map(({ field, label, optional }) => (
        <div key={field} className="signs-field">
          <label className="signs-label" htmlFor={`${id}-${field}`}>{t(label)}</label>
          <select
            id={`${id}-${field}`}
            className="signs-control"
            value={guess.columns[field]}
            onChange={(event) => onChange({ ...guess.columns, [field]: Number(event.target.value) })}
          >
            {(optional || guess.columns[field] < 0) && (
              <option value={-1}>{t(optional ? "signs.columns.none" : "signs.columns.choose")}</option>
            )}
            {options.map(({ column, title, sample }) => (
              <option key={column} value={column}>{sample ? `${title} (${sample})` : title}</option>
            ))}
          </select>
        </div>
      ))}
    </div>
  );
}
