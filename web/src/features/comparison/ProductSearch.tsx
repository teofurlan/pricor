import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { ComparisonApiClient } from "../../shared/api/client";
import type { ProductMatch, ProductMatches } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import { formatInteger } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";
import { FoundRow } from "./FoundRow";

/** A search reads whole lists on the server, so it waits for a pause in the typing. */
const PAUSE_MS = 350;
const MIN_LETTERS = 2;

interface Props {
  api: ComparisonApiClient;
  label: string;
  /** Only in this supplier's list. */
  supplier?: string;
  autoFocus?: boolean;
  /** What can be done with a row, which `describedBy` names. */
  renderKeys(row: ProductMatch, describedBy: string): ReactNode;
}

export function ProductSearch({ api, label, supplier, autoFocus = false, renderKeys }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const [text, setText] = useState("");
  const [found, setFound] = useState<ProductMatches | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const turn = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  const query = text.trim();

  const search = useCallback(async (words: string) => {
    window.clearTimeout(timer.current);
    const current = ++turn.current;
    setSearching(true);
    setError(null);
    try {
      const matches = await api.searchProducts(words, supplier);
      if (current === turn.current) setFound(matches);
    } catch (failure) {
      if (current !== turn.current) return;
      setFound(null);
      setError(describeFailure(failure, language));
    }
    if (current === turn.current) setSearching(false);
  }, [api, supplier, language]);

  useEffect(() => {
    turn.current += 1; // whatever is on its way answers other words
    if (query.length < MIN_LETTERS) {
      setFound(null);
      setError(null);
      setSearching(false);
      return;
    }
    timer.current = window.setTimeout(() => void search(query), PAUSE_MS);
    return () => window.clearTimeout(timer.current);
  }, [query, search]);

  useEffect(() => () => {
    turn.current += 1;
  }, []);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (query.length >= MIN_LETTERS) void search(query);
  }

  function status(): string {
    if (searching) return t("comparison.add.searching");
    if (!found) return "";
    if (found.products.length === 0) return t("comparison.add.noMatches", { query });
    if (found.total > found.products.length) {
      return t("comparison.add.someMatches", {
        count: formatInteger(found.products.length, language),
        total: formatInteger(found.total, language),
      });
    }
    return t(found.total === 1 ? "comparison.add.matches.one" : "comparison.add.matches.other", {
      total: formatInteger(found.total, language),
    });
  }

  return (
    <div className="product-search">
      <form className="compared-field" role="search" onSubmit={submit}>
        <label htmlFor={id}>{label}</label>
        <input
          id={id}
          type="search"
          autoComplete="off"
          autoFocus={autoFocus}
          maxLength={200}
          value={text}
          placeholder={t("comparison.add.placeholder")}
          onChange={(event) => setText(event.target.value)}
        />
      </form>
      <p role="status" className="product-search__status">{status()}</p>
      {error && (
        <div role="alert" className="compared-retry">
          <p className="output-format__issue">{error}</p>
          <Button className="button--action" onClick={() => void search(query)}>{t("admin.retry")}</Button>
        </div>
      )}
      {found && found.products.length > 0 && (
        <ul className="found-rows">
          {found.products.map((row, index) => (
            <li key={`${row.cost.import_id}:${row.cost.row_number}`} className="found-row" aria-label={`${row.supplier}: ${row.cost.description}`}>
              <FoundRow row={row} descriptionId={`${id}-${index}`}>
                {row.repeated_code ? (
                  <p className="found-row__why">{t("comparison.add.repeated", { code: row.supplier_code })}</p>
                ) : (
                  renderKeys(row, `${id}-${index}`)
                )}
              </FoundRow>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
