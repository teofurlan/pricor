import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { StoreItem } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeError } from "../../shared/i18n/serverText";
import { formatFigure, formatInteger } from "../../shared/lib/decimalText";
import { toApiError } from "../../shared/lib/usePreview";
import { Button } from "../../shared/ui/atoms/Button";
import { itemName, searchItems, type LinkTarget, type StoreCatalog } from "./storeReview";

const RESULT_LIMIT = 20;

interface Props {
  target: LinkTarget;
  catalog: StoreCatalog;
  /** Saves the whole selection; none goes back to matching by code. It rejects when it was not saved. */
  onSave(items: StoreItem[]): Promise<void>;
  onCancel(): void;
}

/** Chooses, among the store's products, the ones a supplier code belongs to. */
export function LinkEditor({ target, catalog, onSave, onCancel }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const search = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [chosen, setChosen] = useState<StoreItem[]>(target.linked);
  const [saving, setSaving] = useState<"save" | "remove" | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => search.current?.focus(), []);

  const typed = query.trim() !== "";
  const found = useMemo(() => (typed ? searchItems(catalog, query) : target.candidates), [catalog, query, typed, target.candidates]);
  const results = found.slice(0, RESULT_LIMIT);
  const isChosen = (item: StoreItem) => chosen.some((other) => other.row_number === item.row_number);
  // What is chosen stays in view whatever is typed; a result keeps its place when it is ticked.
  const above = chosen.filter((item) => !results.some((result) => result.row_number === item.row_number));
  const changed = chosen.length !== target.linked.length || chosen.some((item) => !target.linked.includes(item));

  const toggle = (item: StoreItem) =>
    setChosen((current) => (isChosen(item) ? current.filter((other) => other.row_number !== item.row_number) : [...current, item]));

  async function send(items: StoreItem[], action: "save" | "remove") {
    setSaving(action);
    setError(null);
    try {
      await onSave(items);
    } catch (failure) {
      setError(describeError(toApiError(failure), language));
      setSaving(null);
    }
  }

  const option = (item: StoreItem) => {
    const owner = catalog.owners.get(item.row_number);
    // Choosing it takes it away from the other code, so say so before saving.
    const moved = isChosen(item) ? ".moves" : "";
    return (
      <li key={item.row_number}>
        <label className="store-link__option">
          <input type="checkbox" checked={isChosen(item)} disabled={saving !== null} onChange={() => toggle(item)} />
          <span className="store-link__name">
            {itemName(item)}
            {owner !== undefined && owner !== target.code && (
              <span className="store-note">{owner === null ? t(`store.link.ownerElsewhere${moved}`) : t(`store.link.owner${moved}`, { code: owner })}</span>
            )}
          </span>
          <span className="store-link__sku">{item.sku || item.barcode}</span>
          <span className="store-link__price">{item.price === null ? "" : formatFigure(item.price, language)}</span>
        </label>
      </li>
    );
  };

  return (
    <div
      className="store-link"
      role="group"
      aria-labelledby={`${id}-title`}
      onKeyDown={(event) => { if (event.key === "Escape" && !saving) onCancel(); }}
    >
      <p id={`${id}-title`} className="store-link__title">{t("store.link.title", { code: target.code, name: target.description })}</p>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-search`}>{t("store.link.search")}</label>
        <input
          id={`${id}-search`}
          ref={search}
          type="search"
          value={query}
          autoComplete="off"
          aria-describedby={`${id}-hint`}
          onChange={(event) => setQuery(event.target.value)}
        />
        <p id={`${id}-hint`} className="field__hint">{t("store.link.hint")}</p>
      </div>
      {above.length > 0 && <ul className="store-link__list" aria-label={t("store.link.chosen")}>{above.map(option)}</ul>}
      {results.length > 0 && (
        <ul className="store-link__list" aria-label={typed ? t("store.link.results") : t("store.link.candidates")}>{results.map(option)}</ul>
      )}
      <p className="hint" role="status">
        {typed && found.length === 0 && t("store.link.none", { query: query.trim() })}
        {found.length > RESULT_LIMIT && t("store.link.more", { shown: RESULT_LIMIT, count: formatInteger(found.length, language) })}
      </p>
      {error && <p role="alert" className="error">{error}</p>}
      <div className="actions">
        <Button variant="primary" disabled={!changed || chosen.length === 0 || saving !== null} loading={saving === "save"} onClick={() => void send(chosen, "save")}>
          {t("store.link.save")}
        </Button>
        <Button disabled={saving !== null} onClick={onCancel}>{t("store.link.cancel")}</Button>
        {target.hasLinks && (
          <Button variant="link" disabled={saving !== null} loading={saving === "remove"} onClick={() => void send([], "remove")}>
            {t("store.link.remove")}
          </Button>
        )}
      </div>
    </div>
  );
}
