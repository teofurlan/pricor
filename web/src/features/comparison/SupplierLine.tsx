import type { KeyboardEvent, ReactNode } from "react";
import type { ComparedCost, ComparedLine, ComparedProduct, ComparisonBlocker, ComparisonRate, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatDate } from "../../shared/lib/date";
import { formatDecimalText } from "../../shared/lib/decimalText";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";
import { ActionMenu } from "../../shared/ui/molecules/ActionMenu";
import { ConfirmPanel } from "./ConfirmPanel";
import { CoverageForm } from "./CoverageForm";
import { roundedCost } from "./figures";
import { perUnitKey, unitKey } from "./units";

export type LinePanel = "units" | "remove";

export interface SupplierLineProps {
  line: ComparedLine;
  product: ComparedProduct;
  rate: ComparisonRate | null;
  saving: string | null;
  panel: LinePanel | null;
  busy: boolean;
  error: string | null;
  onChooseRow(): void;
  /** Absent when the list of this cost cannot be opened now. */
  onOpenRow?(cost: ComparedCost, supplierCode: string, supplier: string): void;
  onOpenPanel(panel: LinePanel | null): void;
  onSetPresentation(presentation: Presentation): void;
  onRemove(): void;
}

export function SupplierLine({
  line, product, rate, saving, panel, busy, error, onChooseRow, onOpenRow, onOpenPanel, onSetPresentation, onRemove,
}: SupplierLineProps) {
  const { t, language } = useI18n();
  const { presentation, cost, blockers } = line;
  const { supplier } = presentation;
  const isCheapest = product.cheapest.includes(supplier);
  const converted = line.comparable_cost !== null && line.currency !== product.currency;
  const shownCost = line.comparable_cost ?? line.unit_cost;
  const shownCurrency = line.comparable_cost === null ? line.currency : product.currency;
  const isPack = !(Number(presentation.quantity) === 1 && ["piece", "m", "m2", "kg", "l"].includes(presentation.unit));

  const source = cost && (cost.file_name
    ? t("comparison.fileRow", { file: cost.file_name, row: cost.row_number })
    : t("comparison.row", { row: cost.row_number }));

  /** How the cost per unit comes from the one in the list: the pack first, then the currency. */
  const math: string[] = [];
  if (cost && isPack) {
    math.push(t("comparison.covers", {
      cost: roundedCost(cost.unit_cost_net, language),
      currency: cost.currency,
      quantity: formatDecimalText(presentation.quantity, language),
      unit: t(unitKey(presentation.unit, presentation.quantity)),
    }));
  }
  if (converted && line.unit_cost !== null && rate?.snapshot) {
    math.push(t("comparison.converted", {
      cost: roundedCost(line.unit_cost, language),
      currency: line.currency ?? "",
      rate: formatDecimalText(rate.snapshot.rate, language),
    }));
  }

  function explain(blocker: ComparisonBlocker): ReactNode {
    switch (blocker) {
      case "missing_from_latest_list":
        return t(cost ? "comparison.why.missing" : "comparison.why.missingEverywhere", { code: presentation.supplier_code });
      case "ambiguous_code":
        return t("comparison.why.repeated", {
          code: presentation.supplier_code,
          rows: new Intl.ListFormat(language).format(line.repeated_rows.map(String)),
        });
      case "to_review":
        return t("comparison.why.review", { before: presentation.description, now: cost?.description ?? "" });
      case "zero_cost":
        return t("comparison.why.zero");
      case "no_exchange_rate":
        return t("comparison.why.noRate", { currency: line.currency ?? "", target: product.currency });
      case "units_not_convertible":
        return t("comparison.why.units");
    }
  }

  function onPanelKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape" || busy) return;
    event.preventDefault();
    onOpenPanel(null);
  }

  return (
    <li className={`compared-line${isCheapest ? " compared-line--cheapest" : ""}`} aria-label={supplier}>
      <div className="compared-line__who">
        <span className="compared-line__supplier">{supplier}</span>
        {isCheapest && (
          <Badge tone="good">{t(product.tie ? "comparison.label.tie" : "comparison.label.cheapest")}</Badge>
        )}
        {presentation.equivalent && <Badge>{t("comparison.label.equivalent")}</Badge>}
        {line.old_list && <Badge tone="pending">{t("comparison.label.oldList")}</Badge>}
        {blockers.map((blocker) => <Badge key={blocker} tone="bad">{t(`comparison.label.${blocker}`)}</Badge>)}
      </div>

      <p className={`compared-line__cost${blockers.length > 0 ? " compared-line__cost--out" : ""}`}>
        {shownCost === null ? (
          t("comparison.noCost")
        ) : (
          <>
            <span className="compared-line__figure">{roundedCost(shownCost, language)}</span>{" "}
            {shownCurrency} {t(perUnitKey(presentation.unit))}
          </>
        )}
        {isCheapest && saving && (
          <span className="compared-line__saving"> {t("comparison.saving", { pct: saving })}</span>
        )}
      </p>

      <ActionMenu
        label={t("comparison.line.actions", { supplier, product: product.name })}
        disabled={busy}
        items={[
          { id: "units", label: t("comparison.action.units"), onSelect: () => onOpenPanel("units") },
          { id: "row", label: t("comparison.action.row"), onSelect: onChooseRow },
          { id: "remove", label: t("comparison.action.remove"), danger: true, onSelect: () => onOpenPanel("remove") },
        ]}
      />

      <div className="compared-line__detail">
        <p>{presentation.supplier_code} · {cost?.description ?? presentation.description}</p>
        {cost && (
          <p>
            {t("comparison.listOf", { date: formatDate(cost.listed_at) })}
            {" · "}
            {onOpenRow ? (
              <button type="button" className="compared-open" onClick={() => onOpenRow(cost, presentation.supplier_code, supplier)}>
                {source}
              </button>
            ) : source}
          </p>
        )}
        {math.length > 0 && <p>{math.join(" · ")}</p>}
        {blockers.map((blocker) => <p key={blocker} className="compared-line__why">{explain(blocker)}</p>)}
        {blockers.includes("to_review") && panel === null && (
          <Button className="button--action" disabled={busy} onClick={() => onOpenPanel("units")}>
            {t("comparison.review")}
          </Button>
        )}
        {panel === null && (blockers.includes("ambiguous_code") || blockers.includes("missing_from_latest_list")) && (
          <Button className="button--action" disabled={busy} onClick={onChooseRow}>
            {t("comparison.action.row")}
          </Button>
        )}
      </div>

      {panel === "units" && (
        <div className="compared-line__panel" onKeyDown={onPanelKeyDown}>
          <CoverageForm line={line} busy={busy} error={error} onSave={onSetPresentation} onCancel={() => onOpenPanel(null)} />
        </div>
      )}
      {panel === "remove" && (
        <div className="compared-line__panel">
          <ConfirmPanel
            label={t("comparison.action.remove")}
            text={t("comparison.remove.intro", { supplier, product: product.name })}
            confirm={t("comparison.remove.confirm")}
            busy={busy}
            error={error}
            onConfirm={onRemove}
            onCancel={() => onOpenPanel(null)}
          />
        </div>
      )}
    </li>
  );
}
