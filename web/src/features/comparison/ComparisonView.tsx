import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { ComparedCost, ComparedProduct, ComparisonRateChoice, ComparisonTable, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { foldText } from "../../shared/lib/foldText";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { ComparedProductRow, type ComparisonPanel } from "./ComparedProductRow";
import { ExchangeRate } from "./ExchangeRate";
import { missingSuppliers, type AddTarget } from "./picks";

/** What a finished change did, and the product to go back to (none after deleting it). */
export interface ComparisonOutcome {
  message: string;
  product: string | null;
}

export interface ComparisonViewProps {
  state: "loading" | "ready" | "error";
  table: ComparisonTable | null;
  suppliers: string[];
  /** The product to go to when the table arrives. */
  focusProduct?: string | null;
  loadError: string | null;
  actionError: string | null;
  rateError: string | null;
  /** Why the list of a cost could not be opened. */
  openError: string | null;
  /** What is being added, and its form, which takes the place of the table. */
  adding: AddTarget | null;
  addForm: ReactNode;
  busy: boolean;
  panel: ComparisonPanel | null;
  outcome: ComparisonOutcome | null;
  onRetry(): void;
  onUpload(): void;
  onAdd(target: AddTarget): void;
  canOpenRow?(cost: ComparedCost): boolean;
  onOpenRow?(cost: ComparedCost, supplierCode: string, supplier: string): void;
  onChangeRate(choice: ComparisonRateChoice): Promise<boolean>;
  onOpenPanel(panel: ComparisonPanel | null): void;
  onRename(product: ComparedProduct, name: string): void;
  onDelete(product: ComparedProduct): void;
  onSetPresentation(product: ComparedProduct, presentation: Presentation): void;
  onRemoveSupplier(product: ComparedProduct, supplier: string): void;
}

/** From this many products on, the table offers a search box and a count. */
const TOOLBAR_THRESHOLD = 4;

/** Everything a product can be found by: its name and what each supplier calls it. */
function searchText(product: ComparedProduct): string {
  const lines = product.suppliers.flatMap(({ presentation, cost }) => [
    presentation.supplier, presentation.supplier_code, presentation.description, cost?.description ?? "",
  ]);
  return foldText([product.name, ...lines].join("\n"));
}

export function ComparisonView(props: ComparisonViewProps) {
  const { state, table, suppliers, loadError, actionError, rateError, openError, busy, panel, outcome, adding } = props;
  const { t, language } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const addRef = useRef<HTMLDivElement>(null);
  const lastAdding = useRef<AddTarget | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    titleRef.current?.focus();
  }, []);

  // Once: later readings of the table must not move the reader.
  const pendingFocus = useRef(props.focusProduct ?? null);
  useEffect(() => {
    if (state !== "ready" || pendingFocus.current === null) return;
    const rows = Array.from(listRef.current?.querySelectorAll<HTMLElement>("[data-product]") ?? []);
    const row = rows.find((element) => element.dataset.product === pendingFocus.current);
    pendingFocus.current = null;
    row?.scrollIntoView?.({ block: "center" });
    row?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
  }, [state]);

  // A finished change can remove what had the focus, and so does leaving the form that adds a product.
  useEffect(() => {
    const left = lastAdding.current;
    lastAdding.current = adding;
    if (adding || !(outcome || left) || document.activeElement !== document.body) return;
    const id = outcome ? outcome.product : left && left.kind !== "product" ? left.product.id : null;
    const rows = Array.from(listRef.current?.querySelectorAll<HTMLElement>("[data-product]") ?? []);
    const row = rows.find((element) => element.dataset.product === id);
    const back = outcome ? null : addRef.current?.querySelector("button");
    (row?.querySelector<HTMLElement>("[aria-haspopup='menu']") ?? back ?? titleRef.current)?.focus();
  }, [outcome, adding]);

  const products = useMemo(() => table?.products ?? [], [table]);
  const showToolbar = products.length >= TOOLBAR_THRESHOLD;
  const openProduct = panel?.product ?? null;
  const visible = useMemo(() => {
    const words = showToolbar ? foldText(query).split(/\s+/).filter(Boolean) : [];
    // The product being changed stays in sight even when the search would hide it.
    return products.filter((product) => {
      const text = searchText(product);
      return product.id === openProduct || words.every((word) => text.includes(word));
    });
  }, [products, query, showToolbar, openProduct]);
  const canAdd = suppliers.length >= 2;
  const lockedRow = props.onOpenRow !== undefined && products.some((product) =>
    product.suppliers.some(({ cost }) => cost?.file_name && !props.canOpenRow?.(cost)));
  const addKey = (
    <div ref={addRef} className="compared-add">
      <Button
        variant="primary"
        disabled={busy}
        onClick={() => {
          setQuery(""); // so the new product is in sight when it is saved
          props.onAdd({ kind: "product" });
        }}
      >
        {t("comparison.add.action")}
      </Button>
    </div>
  );
  const showTable = state === "ready" && !adding;
  const total = formatInteger(products.length, language);

  return (
    <main className="stage suppliers-stage">
      <header>
        <h1 ref={titleRef} tabIndex={-1} className="stage__title">{t("comparison.title")}</h1>
        <p className="stage__lede suppliers-lede">{t("comparison.lede")}</p>
      </header>

      <div role="status" className="suppliers-outcome">
        {outcome && <p className="suppliers-outcome__text">{outcome.message}</p>}
      </div>

      {state === "loading" && <TapeLoader text={t("common.loading")} />}

      {state === "error" && (
        <section className="error" role="alert">
          <p>{loadError ?? t("error.network_error")}</p>
          <Button onClick={props.onRetry}>{t("admin.retry")}</Button>
        </section>
      )}

      {openError && <p role="alert" className="error">{openError}</p>}

      {state === "ready" && adding && props.addForm}

      {showTable && products.length === 0 && (
        <section className="home-card suppliers-empty">
          {!canAdd ? (
            <>
              <h2>{t("comparison.empty.suppliers.title")}</h2>
              <p className="lede">{t("comparison.empty.suppliers.body")}</p>
              <Button variant="primary" onClick={props.onUpload}>{t("suppliers.empty.action")}</Button>
            </>
          ) : (
            <>
              <h2>{t("comparison.empty.products.title")}</h2>
              <p className="lede">{t("comparison.empty.products.body")}</p>
              {addKey}
            </>
          )}
        </section>
      )}

      {showTable && canAdd && products.length > 0 && addKey}

      {showTable && table?.exchange_rate && (
        <ExchangeRate rate={table.exchange_rate} busy={busy} error={rateError} onChange={props.onChangeRate} />
      )}

      {showTable && showToolbar && (
        <div className="suppliers-toolbar">
          <p className="suppliers-toolbar__count" aria-live="polite">
            {visible.length === products.length
              ? t("comparison.count.all", { total })
              : t("comparison.count.some", { count: formatInteger(visible.length, language), total })}
          </p>
          <div className="suppliers-toolbar__filter">
            <label htmlFor="comparison-filter" className="sr-only">{t("comparison.search.label")}</label>
            <input
              id="comparison-filter"
              type="search"
              value={query}
              placeholder={t("comparison.search.placeholder")}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
        </div>
      )}

      {showTable && products.length > 0 && (
        <>
          <section className="home-card suppliers-card" aria-label={t("comparison.title")}>
            {visible.length === 0 ? (
              <div className="suppliers-no-match">
                <p>{t("comparison.search.noMatches", { query: query.trim() })}</p>
                <Button onClick={() => setQuery("")}>{t("suppliers.search.clear")}</Button>
              </div>
            ) : (
              <div className="suppliers-list" ref={listRef}>
                {visible.map((product) => {
                  const open = panel?.product === product.id ? panel : null;
                  return (
                    <ComparedProductRow
                      key={product.id}
                      product={product}
                      rate={table?.exchange_rate ?? null}
                      panel={open}
                      busy={busy}
                      error={open ? actionError : null}
                      canAddSupplier={missingSuppliers(product, suppliers).length > 0}
                      onAdd={props.onAdd}
                      canOpenRow={props.canOpenRow}
                      onOpenRow={props.onOpenRow}
                      onOpenPanel={props.onOpenPanel}
                      onRename={(name) => props.onRename(product, name)}
                      onDelete={() => props.onDelete(product)}
                      onSetPresentation={(presentation) => props.onSetPresentation(product, presentation)}
                      onRemoveSupplier={(supplier) => props.onRemoveSupplier(product, supplier)}
                    />
                  );
                })}
              </div>
            )}
          </section>
          <p className="compared-scope">{t("comparison.scope")}</p>
          {lockedRow && <p className="compared-scope">{t("comparison.rowsLocked")}</p>}
        </>
      )}
    </main>
  );
}
