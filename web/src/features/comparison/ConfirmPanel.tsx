import { useEffect, useRef, type KeyboardEvent } from "react";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";

interface Props {
  label: string;
  text: string;
  confirm: string;
  busy: boolean;
  error: string | null;
  onConfirm(): void;
  onCancel(): void;
}

/** Asks before removing something. The panel takes the focus, not its red key, so a held Enter cannot confirm. */
export function ConfirmPanel({ label, text, confirm, busy, error, onConfirm, onCancel }: Props) {
  const { t } = useI18n();
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    panelRef.current?.focus();
  }, []);

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape" || busy) return;
    event.preventDefault();
    onCancel();
  }

  return (
    <div
      ref={panelRef}
      tabIndex={-1}
      className="supplier-panel supplier-panel--danger"
      role="group"
      aria-label={label}
      onKeyDown={onKeyDown}
    >
      <p className="supplier-panel__intro">{text}</p>
      {error && <p role="alert" className="output-format__issue">{error}</p>}
      <div className="actions">
        <Button className="button--danger" loading={busy} disabled={busy} onClick={onConfirm}>{confirm}</Button>
        <Button disabled={busy} onClick={onCancel}>{t("memory.cancel")}</Button>
      </div>
    </div>
  );
}
