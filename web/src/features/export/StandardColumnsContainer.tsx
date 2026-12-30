import { useEffect, useRef, useState } from "react";
import type { StandardColumnsApiClient } from "../../shared/api/client";
import type { ColumnChoice, PreviewColumn } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import { Button } from "../../shared/ui/atoms/Button";
import { ColumnPicker } from "./ColumnPicker";
import { OUTPUT_FIELDS } from "./OutputFormatContainer";

interface Props {
  api: StandardColumnsApiClient;
  /** The standard columns this list brings, hidden ones too, in the store's order. */
  columns: PreviewColumn[];
  /** The columns are being read again: the ones on screen may be old. */
  busy: boolean;
  /** Columns are being chosen or saved: signing now would use the previous ones. */
  onEditing(editing: boolean): void;
  onSaved(): void;
}

/** Whether this list's columns differ from the ones Pricor writes on its own. */
const isCustomized = (columns: PreviewColumn[]) =>
  columns.some((column) => !column.visible || column.name !== column.standard_name)
  || columns.some((column, index) => index > 0 && OUTPUT_FIELDS.indexOf(column.field) < OUTPUT_FIELDS.indexOf(columns[index - 1].field));

/** Opens the choice of standard columns and saves it for every later list. */
export function StandardColumnsContainer({ api, columns, busy, onEditing, onSaved }: Props) {
  const { t, language } = useI18n();
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  const slotRef = useRef<HTMLDivElement>(null);
  const returnFocus = useRef(false);

  const notify = useRef(onEditing);
  notify.current = onEditing;
  useEffect(() => {
    notify.current(open);
    return () => notify.current(false);
  }, [open]);

  // Closing removes the control that had the focus, so it goes back to the one that opened it.
  useEffect(() => {
    if (open || busy || !returnFocus.current) return;
    returnFocus.current = false;
    slotRef.current?.querySelector("button")?.focus();
  }, [open, busy]);

  function close() {
    returnFocus.current = true;
    setFailure(null);
    setOpen(false);
  }

  async function run(action: () => Promise<unknown>) {
    setSaving(true);
    setFailure(null);
    try {
      await action();
      close();
      onSaved();
    } catch (caught) {
      setFailure(caught);
    } finally {
      setSaving(false);
    }
  }

  if (!open) {
    return (
      <div ref={slotRef} className="column-picker__open">
        <Button disabled={busy} onClick={() => setOpen(true)}>{t("columnPicker.open")}</Button>
      </div>
    );
  }
  return (
    <ColumnPicker
      columns={columns}
      busy={saving}
      error={failure === null ? null : describeFailure(failure, language)}
      onSave={(choices: ColumnChoice[]) => void run(() => api.chooseStandardColumns(choices))}
      onReset={isCustomized(columns) ? () => void run(() => api.resetStandardColumns()) : undefined}
      onCancel={close}
    />
  );
}
