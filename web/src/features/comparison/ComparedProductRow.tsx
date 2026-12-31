import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { ComparedCost, ComparedProduct, ComparisonRate, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { ActionMenu } from "../../shared/ui/molecules/ActionMenu";
import { ConfirmPanel } from "./ConfirmPanel";
import { savingPercent, sortedLines } from "./figures";
import type { AddTarget } from "./picks";
import { SupplierLine, type LinePanel } from "./SupplierLine";

/** The one open panel of the table: of a product, or of one of its suppliers. */
export type ComparisonPanel =
  | { product: string; kind: "rename" | "delete" }
  | { product: string; kind: LinePanel; supplier: string };

export interface ComparedProductRowProps {
  product: ComparedProduct;
  rate: ComparisonRate | null;
  panel: ComparisonPanel | null;
  busy: boolean;
  error: string | null;
  /** Whether there is a supplier that this product does not have. */
  canAddSupplier: boolean;
  onAdd(target: AddTarget): void;
  canOpenRow?(cost: ComparedCost): boolean;
  onOpenRow?(cost: ComparedCost, supplierCode: string, supplier: string): void;
  onOpenPanel(panel: ComparisonPanel | null): void;
  onRename(name: string): void;
  onDelete(): void;
  onSetPresentation(presentation: Presentation): void;
  onRemoveSupplier(supplier: string): void;
}

export function ComparedProductRow({
  product, rate, panel, busy, error, canAddSupplier, onAdd, canOpenRow, onOpenRow, onOpenPanel, onRename, onDelete, onSetPresentation, onRemoveSupplier,
}: ComparedProductRowProps) {
  const { t, language } = useI18n();
  const id = useId();
  const rowRef = useRef<HTMLElement>(null);
  const lastPanel = useRef<ComparisonPanel | null>(null);
  const [name, setName] = useState(product.name);

  // Closing a panel removes the control that had the focus: go back to the menu that opened it.
  useEffect(() => {
    const closed = lastPanel.current;
    lastPanel.current = panel;
    if (panel?.kind === "rename") setName(product.name);
    if (panel !== null || closed === null || document.activeElement !== document.body) return;
    const lines = Array.from(rowRef.current?.querySelectorAll<HTMLElement>("li[aria-label]") ?? []);
    const line = "supplier" in closed ? lines.find((item) => item.getAttribute("aria-label") === closed.supplier) : null;
    (line ?? rowRef.current)?.querySelector<HTMLElement>("[aria-haspopup='menu']")?.focus();
  }, [panel, product.name]);

  const trimmed = name.trim();
  const unchanged = trimmed === "" || trimmed === product.name;

  function submitName(event: FormEvent) {
    event.preventDefault();
    if (!unchanged) onRename(trimmed);
  }

  function onPanelKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape" || busy) return;
    event.preventDefault();
    onOpenPanel(null);
  }

  return (
    <article ref={rowRef} className="compared-product" aria-labelledby={`${id}-name`} data-product={product.id}>
      <header className="compared-product__head">
        <h2 id={`${id}-name`} tabIndex={-1} className="compared-product__name">{product.name}</h2>
        <ActionMenu
          label={t("comparison.product.actions", { product: product.name })}
          disabled={busy}
          items={[
            ...(canAddSupplier
              ? [{ id: "supplier", label: t("comparison.action.addSupplier"), onSelect: () => onAdd({ kind: "supplier", product }) }]
              : []),
            { id: "rename", label: t("suppliers.action.rename"), onSelect: () => onOpenPanel({ product: product.id, kind: "rename" }) },
            { id: "delete", label: t("suppliers.action.delete"), danger: true, onSelect: () => onOpenPanel({ product: product.id, kind: "delete" }) },
          ]}
        />
      </header>

      {panel?.kind === "rename" && (
        <form className="supplier-panel" aria-label={t("suppliers.action.rename")} onSubmit={submitName} onKeyDown={onPanelKeyDown}>
          <label htmlFor={`${id}-rename`}>{t("comparison.rename.label", { product: product.name })}</label>
          <div className="supplier-panel__controls">
            <input
              id={`${id}-rename`}
              autoComplete="off"
              autoFocus
              maxLength={200}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <Button variant="primary" type="submit" loading={busy} disabled={busy || unchanged}>
              {t("suppliers.rename.save")}
            </Button>
            <Button disabled={busy} onClick={() => onOpenPanel(null)}>{t("memory.cancel")}</Button>
          </div>
          {error && <p role="alert" className="output-format__issue">{error}</p>}
        </form>
      )}
      {panel?.kind === "delete" && (
        <ConfirmPanel
          label={t("suppliers.action.delete")}
          text={t("comparison.delete.intro", { product: product.name })}
          confirm={t("comparison.delete.confirm")}
          busy={busy}
          error={error}
          onConfirm={onDelete}
          onCancel={() => onOpenPanel(null)}
        />
      )}

      {product.cheapest.length === 0 && (
        <p className="compared-product__note">
          {t(product.suppliers.length < 2 ? "comparison.needsSupplier" : "comparison.noCheapest")}
        </p>
      )}
      <ul className="compared-lines">
        {sortedLines(product.suppliers).map((line) => {
          const { supplier } = line.presentation;
          const open = panel !== null && "supplier" in panel && panel.supplier === supplier ? panel.kind : null;
          return (
            <SupplierLine
              key={supplier}
              line={line}
              product={product}
              rate={rate}
              saving={savingPercent(product.suppliers, product.cheapest, language)}
              panel={open}
              busy={busy}
              error={open ? error : null}
              onChooseRow={() => onAdd({ kind: "row", product, supplier })}
              onOpenRow={line.cost?.file_name && canOpenRow?.(line.cost) ? onOpenRow : undefined}
              onOpenPanel={(kind) => onOpenPanel(kind && { product: product.id, kind, supplier })}
              onSetPresentation={onSetPresentation}
              onRemove={() => onRemoveSupplier(supplier)}
            />
          );
        })}
      </ul>
    </article>
  );
}
