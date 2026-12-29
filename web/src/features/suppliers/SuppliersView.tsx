import { useEffect, useMemo, useRef, useState } from "react";
import type { SuppliersOverview } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { SupplierRow, type SupplierPanel } from "./SupplierRow";

export interface SuppliersViewProps {
  state: "loading" | "ready" | "error";
  overview: SuppliersOverview | null;
  loadError: string | null;
  actionError: string | null;
  busy: boolean;
  canEditMarkup: boolean;
  activeRow: { supplier: string; panel: SupplierPanel } | null;
  onRetry(): void;
  onUpload(): void;
  onSelectPanel(supplier: string, panel: SupplierPanel): void;
  onSaveMarkup(supplier: string, markup: string | null): void;
  onRename(supplier: string, newName: string): void;
  onMerge(source: string, target: string): void;
  onDelete(supplier: string): void;
  onOpenNotesForSupplier?: (supplierName: string) => void;
}

const SEARCH_THRESHOLD = 4;

function fold(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim()
    .toLowerCase();
}

export function SuppliersView({
  state,
  overview,
  loadError,
  actionError,
  busy,
  canEditMarkup,
  activeRow,
  onRetry,
  onUpload,
  onSelectPanel,
  onSaveMarkup,
  onRename,
  onMerge,
  onDelete,
  onOpenNotesForSupplier,
}: SuppliersViewProps) {
  const { t } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    titleRef.current?.focus();
  }, []);

  const suppliers = overview?.suppliers ?? [];
  const showSearch = suppliers.length >= SEARCH_THRESHOLD;
  const filtered = useMemo(() => {
    const q = fold(query);
    if (!q) return suppliers;
    return suppliers.filter((item) => fold(item.name).includes(q));
  }, [suppliers, query]);

  return (
    <main className="stage suppliers-stage">
      <header className="suppliers-head">
        <div>
          <h1 ref={titleRef} tabIndex={-1} className="stage__title">{t("suppliers.title")}</h1>
          <p className="stage__lede">{t("suppliers.lede")}</p>
        </div>
        {state === "ready" && showSearch && (
          <div className="suppliers-search">
            <label htmlFor="suppliers-filter" className="sr-only">{t("suppliers.search.label")}</label>
            <input
              id="suppliers-filter"
              type="search"
              value={query}
              placeholder={t("suppliers.search.placeholder")}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
        )}
      </header>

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

      {state === "ready" && suppliers.length > 0 && (
        <section className="home-card suppliers-card" aria-label={t("suppliers.title")}>
          {filtered.length === 0 ? (
            <p className="suppliers-empty__filter">
              {t("suppliers.search.noMatches", { query: query.trim() })}
            </p>
          ) : (
            <div className="suppliers-list">
              {filtered.map((supplier) => {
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
