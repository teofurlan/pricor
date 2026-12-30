import { useEffect, useMemo, useRef, useState } from "react";
import type { SuppliersOverview, SupplierSummary } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { foldText } from "../../shared/lib/foldText";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { SupplierRow, type SupplierPanel } from "./SupplierRow";

/** What a finished change did, and the supplier the user should land on (none after a delete). */
export interface SuppliersOutcome {
  message: string;
  supplier: string | null;
}

type SortOrder = "name" | "recent";

export interface SuppliersViewProps {
  state: "loading" | "ready" | "error";
  overview: SuppliersOverview | null;
  loadError: string | null;
  actionError: string | null;
  busy: boolean;
  canEditMarkup: boolean;
  activeRow: { supplier: string; panel: SupplierPanel } | null;
  outcome: SuppliersOutcome | null;
  onRetry(): void;
  onUpload(): void;
  onSelectPanel(supplier: string, panel: SupplierPanel): void;
  onSaveMarkup(supplier: string, markup: string | null): void;
  onRename(supplier: string, newName: string): void;
  onMerge(source: string, target: string): void;
  onDelete(supplier: string): void;
  onOpenNotesForSupplier?: (supplierName: string) => void;
}

/** From this many suppliers on, the list offers a filter, an order and a count. */
const TOOLBAR_THRESHOLD = 4;

/** The latest list first; suppliers without lists go last. The API already sorts by name. */
function byLatestList(a: SupplierSummary, b: SupplierSummary): number {
  return (b.last_import_at ?? "").localeCompare(a.last_import_at ?? "");
}

export function SuppliersView({
  state,
  overview,
  loadError,
  actionError,
  busy,
  canEditMarkup,
  activeRow,
  outcome,
  onRetry,
  onUpload,
  onSelectPanel,
  onSaveMarkup,
  onRename,
  onMerge,
  onDelete,
  onOpenNotesForSupplier,
}: SuppliersViewProps) {
  const { t, language } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [order, setOrder] = useState<SortOrder>("name");

  useEffect(() => {
    titleRef.current?.focus();
  }, []);

  // A finished change removes or remounts the row that had the focus.
  useEffect(() => {
    if (!outcome) return;
    const rows = Array.from(listRef.current?.querySelectorAll<HTMLElement>("[data-supplier]") ?? []);
    const row = rows.find((element) => element.dataset.supplier === outcome.supplier);
    (row?.querySelector<HTMLElement>("[aria-haspopup='menu']") ?? titleRef.current)?.focus();
  }, [outcome]);

  const suppliers = overview?.suppliers ?? [];
  const showToolbar = suppliers.length >= TOOLBAR_THRESHOLD;
  const openSupplier = activeRow?.supplier ?? null;
  const visible = useMemo(() => {
    const needle = showToolbar ? foldText(query.trim()) : "";
    // The supplier being edited stays in sight even when the filter would hide it.
    const matching = suppliers.filter(
      (item) => foldText(item.name).includes(needle) || item.name === openSupplier,
    );
    return order === "recent" ? matching.sort(byLatestList) : matching;
  }, [suppliers, query, order, showToolbar, openSupplier]);
  const total = formatInteger(suppliers.length, language);

  return (
    <main className="stage suppliers-stage">
      <header>
        <h1 ref={titleRef} tabIndex={-1} className="stage__title">{t("suppliers.title")}</h1>
        <p className="stage__lede suppliers-lede">{t("suppliers.lede")}</p>
      </header>

      <div role="status" className="suppliers-outcome">
        {outcome && <p className="suppliers-outcome__text">{outcome.message}</p>}
      </div>

      {state === "loading" && <TapeLoader text={t("common.loading")} />}

      {state === "error" && (
        <section className="error" role="alert">
          <p>{loadError ?? t("error.network_error")}</p>
          <Button onClick={onRetry}>{t("admin.retry")}</Button>
        </section>
      )}

      {state === "ready" && suppliers.length === 0 && (
        <section className="home-card suppliers-empty">
          <h2>{t("suppliers.empty.title")}</h2>
          <p className="lede">{t("suppliers.empty.body")}</p>
          <Button variant="primary" onClick={onUpload}>{t("suppliers.empty.action")}</Button>
        </section>
      )}

      {state === "ready" && showToolbar && (
        <div className="suppliers-toolbar">
          <p className="suppliers-toolbar__count" aria-live="polite">
            {visible.length === suppliers.length
              ? t("suppliers.count.all", { total })
              : t("suppliers.count.some", { count: formatInteger(visible.length, language), total })}
          </p>
          <div className="suppliers-toolbar__sort">
            <label htmlFor="suppliers-order">{t("suppliers.sort.label")}</label>
            <select id="suppliers-order" value={order} onChange={(event) => setOrder(event.target.value as SortOrder)}>
              <option value="name">{t("suppliers.sort.name")}</option>
              <option value="recent">{t("suppliers.sort.recent")}</option>
            </select>
          </div>
          <div className="suppliers-toolbar__filter">
            <label htmlFor="suppliers-filter" className="sr-only">{t("suppliers.search.label")}</label>
            <input
              id="suppliers-filter"
              type="search"
              value={query}
              placeholder={t("suppliers.search.placeholder")}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
        </div>
      )}

      {state === "ready" && suppliers.length > 0 && (
        <section className="home-card suppliers-card" aria-label={t("suppliers.title")}>
          {visible.length === 0 ? (
            <div className="suppliers-no-match">
              <p>{t("suppliers.search.noMatches", { query: query.trim() })}</p>
              <Button onClick={() => setQuery("")}>{t("suppliers.search.clear")}</Button>
            </div>
          ) : (
            <div className="suppliers-list" ref={listRef}>
              {visible.map((supplier) => {
                const isRowActive = activeRow?.supplier === supplier.name;
                return (
                  <SupplierRow
                    key={supplier.name}
                    supplier={supplier}
                    allSuppliers={suppliers}
                    storeMarkupPercent={overview?.store_markup_percent ?? null}
                    activePanel={isRowActive ? activeRow.panel : null}
                    busy={busy}
                    canEditMarkup={canEditMarkup}
                    error={isRowActive ? actionError : null}
                    onTogglePanel={(panel) => onSelectPanel(supplier.name, panel)}
                    onSaveMarkup={onSaveMarkup}
                    onRename={onRename}
                    onMerge={onMerge}
                    onDelete={onDelete}
                    onOpenNotesForSupplier={onOpenNotesForSupplier}
                  />
                );
              })}
            </div>
          )}
        </section>
      )}
    </main>
  );
}
