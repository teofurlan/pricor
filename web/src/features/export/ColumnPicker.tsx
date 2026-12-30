import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { ColumnChoice, PreviewColumn } from "../../shared/api/types";
import { isTextKey, useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { ReorderHandle } from "./ReorderHandle";
import { useColumnReorder } from "./useColumnReorder";

interface Row extends PreviewColumn {
  key: number;
}

interface Props {
  columns: PreviewColumn[];
  busy: boolean;
  /** The message of the last change that failed. */
  error: string | null;
  /** Every column in the chosen order; an emptied name asks for the standard one. */
  onSave(choices: ColumnChoice[]): void;
  /** Undoes every change; absent when there is none. */
  onReset?(): void;
  onCancel(): void;
}

/** Which standard columns the products file carries, under which name and in which order. */
export function ColumnPicker({ columns, busy, error, onSave, onReset, onCancel }: Props) {
  const { t } = useI18n();
  const id = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const [initial] = useState<Row[]>(() => columns.map((column, key) => ({ ...column, key })));
  const [rows, setRows] = useState(initial);

  useEffect(() => { formRef.current?.focus(); }, []);

  const edit = (key: number, change: Partial<Row>) =>
    setRows((current) => current.map((row) => (row.key === key ? { ...row, ...change } : row)));
  const moveTo = (key: number, index: number) => setRows((current) => {
    const moved = current.find((row) => row.key === key);
    if (!moved) return current;
    const rest = current.filter((row) => row.key !== key);
    return [...rest.slice(0, index), moved, ...rest.slice(index)];
  });
  const reorder = useColumnReorder<HTMLUListElement>(rows, moveTo);

  const written = (row: Row) => (row.name.trim() || row.standard_name).toLowerCase();
  const repeated = (row: Row) => row.visible && rows.some((other) => other.key !== row.key && other.visible && written(other) === written(row));
  const changed = rows.some((row, index) => row !== initial[index]
    && (row.key !== initial[index].key || row.visible !== initial[index].visible || row.name.trim() !== initial[index].name));
  const canSave = !busy && changed && rows.some((row) => row.visible) && !rows.some(repeated);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (canSave) onSave(rows.map(({ field, visible, name }) => ({ field, visible, name: name.trim() || null })));
  }

  return (
    <form ref={formRef} tabIndex={-1} className="column-picker" aria-label={t("columnPicker.title")} aria-describedby={`${id}-hint`} onSubmit={submit}>
      <p id={`${id}-hint`} className="field__hint">{t("columnPicker.hint")}</p>
      <p id={`${id}-reorder`} className="sr-only">{t("format.reorder.help")}</p>
      <p className="sr-only" aria-live="assertive">{reorder.announcement}</p>
      <ul ref={reorder.bodyRef} className="column-picker__rows" aria-label={t("columnPicker.title")}>
        {rows.map((row, index) => {
          const key = `field.${row.field}`;
          const label = isTextKey(key) ? t(key) : row.standard_name;
          const issue = repeated(row);
          return (
            <li key={row.key} data-column-key={row.key} className={`column-picker__row${reorder.activeKey === row.key ? " column-picker__row--moving" : ""}`}>
              <ReorderHandle label={label} describedBy={`${id}-reorder`} disabled={busy || rows.length < 2} {...reorder.handleProps(row, index)} />
              <label className="column-picker__toggle">
                <input type="checkbox" checked={row.visible} disabled={busy} onChange={(event) => edit(row.key, { visible: event.target.checked })} />
                <span>{label}</span>
              </label>
              <div className="column-picker__name">
                <input
                  aria-label={t("columnPicker.name", { name: label })}
                  value={row.name}
                  placeholder={row.standard_name}
                  maxLength={100}
                  autoComplete="off"
                  disabled={busy || !row.visible}
                  aria-invalid={issue}
                  aria-describedby={issue ? `${id}-issue-${row.key}` : undefined}
                  onChange={(event) => edit(row.key, { name: event.target.value })}
                />
                {issue && <p id={`${id}-issue-${row.key}`} className="output-format__issue">{t("format.error.duplicate")}</p>}
              </div>
              <div className="column-picker__keys">
                <button type="button" className="icon-key" aria-label={t("format.moveUp", { name: label })} disabled={busy || index === 0} onClick={() => moveTo(row.key, index - 1)}>↑</button>
                <button type="button" className="icon-key" aria-label={t("format.moveDown", { name: label })} disabled={busy || index === rows.length - 1} onClick={() => moveTo(row.key, index + 1)}>↓</button>
              </div>
            </li>
          );
        })}
      </ul>
      {error && <p role="alert" className="output-format__issue">{error}</p>}
      <div className="column-picker__actions">
        <Button type="submit" variant="primary" disabled={!canSave}>{t("columnPicker.save")}</Button>
        <Button variant="link" disabled={busy} onClick={onCancel}>{t("columnPicker.cancel")}</Button>
        {onReset && <Button variant="link" disabled={busy} onClick={onReset}>{t("columnPicker.reset")}</Button>}
      </div>
    </form>
  );
}
