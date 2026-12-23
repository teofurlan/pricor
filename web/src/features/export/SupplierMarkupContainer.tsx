import { useEffect, useRef, useState } from "react";
import type { SupplierMarkupApiClient } from "../../shared/api/client";
import type { SupplierMarkup } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import { SupplierMarkupBar } from "./SupplierMarkupBar";

interface Props {
  api: SupplierMarkupApiClient;
  supplier: string;
  /** The store-wide markup now in force; a change makes the bar read the supplier's again. */
  storeMarkup: string | null;
  /** A markup is being typed or saved: signing now would use the previous one. */
  onEditing(editing: boolean): void;
  /** The markup was saved or cleared. */
  onSaved?(): void;
  /** Replaces the note under the field, which by default is about signing. */
  hint?: string;
}

/** Loads and saves the markup of one supplier for `SupplierMarkupBar`. */
export function SupplierMarkupContainer({ api, supplier, storeMarkup, onEditing, onSaved, hint }: Props) {
  const { language } = useI18n();
  const [markup, setMarkup] = useState<SupplierMarkup | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    api.getSupplierMarkup(supplier)
      .then((stored) => { if (active) setMarkup(stored); })
      .catch((caught: unknown) => { if (active) setFailure(caught); });
    return () => { active = false; };
  }, [api, supplier, storeMarkup]);

  const editing = draft !== null || busy;
  const notify = useRef(onEditing);
  notify.current = onEditing;
  useEffect(() => {
    notify.current(editing);
    return () => notify.current(false);
  }, [editing]);

  async function save(percent: string | null) {
    setBusy(true);
    setFailure(null);
    try {
      setMarkup(await api.setSupplierMarkup(supplier, percent));
      setDraft(null);
      onSaved?.();
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  function edit(next: string | null) {
    setFailure(null);
    setDraft(next);
  }

  const error = failure === null ? null : describeFailure(failure, language);
  if (!markup) return error ? <p role="alert" className="output-format__issue">{error}</p> : null;
  return <SupplierMarkupBar markup={markup} draft={draft} busy={busy} error={error} hint={hint} onDraft={edit} onSave={(percent) => void save(percent)} />;
}
