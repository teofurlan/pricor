import { useId, type FormEvent } from "react";
import type { SupplierMarkup } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { parseMarkup, percentText } from "./PricingControl";

interface Props {
  markup: SupplierMarkup;
  /** The markup exactly as typed; null while it is only shown. */
  draft: string | null;
  busy: boolean;
  /** The message of the last change that failed. */
  error: string | null;
  hint?: string;
  onDraft(draft: string | null): void;
  /** Saves a markup for this supplier; null goes back to the store-wide one. */
  onSave(markup: string | null): void;
}

/** The markup the selling price of this list will use, and the way to give this supplier its own. */
export function SupplierMarkupBar({ markup, draft, busy, error, hint, onDraft, onSave }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const own = percentText(markup.markup_percent, language);
  const store = percentText(markup.store_markup_percent, language);
  const invalid = draft !== null && draft.trim() !== "" && parseMarkup(draft) === null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft !== null && parseMarkup(draft) !== null) onSave(draft.trim());
  }

  if (draft === null) {
    return (
      <div className="approve-format-bar">
        <span>
          {own ? t("supplierMarkup.own", { supplier: markup.supplier, pct: own }) : store ? t("supplierMarkup.store", { pct: store }) : t("supplierMarkup.none")}
        </span>
        <Button variant="link" disabled={busy} onClick={() => onDraft(own)}>
          {t(own ? "supplierMarkup.change" : store ? "supplierMarkup.set" : "supplierMarkup.setFirst")}
        </Button>
        {own && (
          <Button variant="link" disabled={busy} onClick={() => onSave(null)}>
            {store ? t("supplierMarkup.clear", { pct: store }) : t("supplierMarkup.remove")}
          </Button>
        )}
        {error && <p role="alert" className="output-format__issue">{error}</p>}
      </div>
    );
  }
  return (
    <form className="approve-format-bar supplier-markup" onSubmit={submit}>
      <label htmlFor={`${id}-markup`}>{t("supplierMarkup.label", { supplier: markup.supplier })}</label>
      <input
        id={`${id}-markup`}
        inputMode="decimal"
        autoComplete="off"
        autoFocus
        maxLength={9}
        value={draft}
        aria-invalid={invalid}
        aria-describedby={invalid ? `${id}-error` : `${id}-hint`}
        onChange={(event) => onDraft(event.target.value)}
      />
      <Button type="submit" disabled={busy || parseMarkup(draft) === null}>{t("supplierMarkup.save")}</Button>
      <Button variant="link" disabled={busy} onClick={() => onDraft(null)}>{t("supplierMarkup.cancel")}</Button>
      {invalid
        ? <p id={`${id}-error`} className="output-format__issue">{t("pricing.error.markup")}</p>
        : <p id={`${id}-hint`} className="field__hint">{hint ?? t("supplierMarkup.hint")}</p>}
      {error && <p role="alert" className="output-format__issue">{error}</p>}
    </form>
  );
}
