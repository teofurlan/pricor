import type { ReactNode } from "react";
import type { PreviewTotals, PriceReport } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatDecimalText, formatFigure, formatInteger } from "../../shared/lib/decimalText";
import { formatDate } from "../../shared/lib/date";
import { signedPercent } from "../../shared/lib/percent";
import { averageIncrease } from "./remito";
import { Button } from "../../shared/ui/atoms/Button";
import { usePendingAction } from "../../shared/ui/atoms/usePendingAction";

/** What is known about the supplier's earlier list, and when. */
export type Comparison =
  | { kind: "unknown" }
  | { kind: "first" }
  /** Before signing: an earlier approved list exists, so the comparison will follow the signature. */
  | { kind: "pending"; since: string }
  | { kind: "loading" }
  | { kind: "report"; report: PriceReport };

export interface Assumption {
  id: string;
  /** What was taken as true, in the user's words. */
  item: string;
  /** The question it answers, when there is one. */
  question?: string;
  /** The answer comes from the supplier's previous list. */
  reused?: boolean;
  /** What the file says against it, when the user confirmed it anyway. */
  warning?: string;
}

interface Props {
  totals: PreviewTotals;
  supplier: string;
  comparison: Comparison;
  /** What the list changes in the compared products, before signing. */
  cheapest?: ReactNode;
  assumptions: Assumption[];
  /** The remito is signed: the figures stay, the controls go. */
  signed: boolean;
  busy?: boolean;
  /** The start of the file to be downloaded, before signing. */
  filePreview?: ReactNode;
  formatSummary?: string;
  onOpenFormat?(): void;
  markup?: ReactNode;
  signBlocked?: boolean;
  onChange?(assumption: Assumption): void;
  onRows?(): void;
  onBack?(): void;
  onSign?(): void;
  /** Opens the full price-change report (after signing). */
  onReport?(): void;
}

function Figure({ label, value, tone, note, children }: { label: string; value: string; tone?: "up" | "warn"; note?: string; children?: ReactNode }) {
  return (
    <div className="remito__figure" role="group" aria-label={label}>
      <strong className={tone ? `remito__value remito__value--${tone}` : "remito__value"}>{value}</strong>
      <span className="remito__label">{label}{note && <> · <span className="remito__note">{note}</span></>}</span>
      {children}
    </div>
  );
}

/** The list as a remito: three figures, what changed, what was taken as true, and the signature. */
export function RemitoSummary({ totals, supplier, comparison, cheapest, assumptions, signed, busy = false, filePreview, formatSummary, onOpenFormat, markup, signBlocked = false, onChange, onRows, onBack, onSign, onReport }: Props) {
  const { t, language } = useI18n();
  const pending = usePendingAction<"sign">(busy);
  const count = (value: number) => formatInteger(value, language);
  const report = comparison.kind === "report" ? comparison.report : null;
  const average = report ? averageIncrease(report) : null;
  const adds = totals.accepted + totals.rejected === totals.data_rows;
  const changedSince = report ? formatDate(report.previous_import.imported_at) : null;
  /** After signing a recurring list, the median change and the anomalies sit with the figures. */
  const signedReport = signed ? report : null;
  const median = signedReport?.summary.median_change_pct ?? null;

  return (
    <div className="remito">
      {!adds && (
        <p role="alert" className="counts__alert">
          {t("counts.mismatch", { accepted: count(totals.accepted), rejected: count(totals.rejected), total: count(totals.data_rows) })}
        </p>
      )}

      <div className="remito__figures">
        <Figure label={t("remito.ready")} value={count(totals.accepted)} />
        {report && (
          <Figure
            label={t("remito.up")}
            value={count(report.summary.increases)}
            tone="up"
            note={average ? t("remito.upAverage", { pct: formatDecimalText(average, language) }) : undefined}
          />
        )}
        <Figure label={t("remito.review")} value={count(totals.rejected)} tone={totals.rejected > 0 ? "warn" : undefined} note={t("remito.reviewTag")}>
          {totals.rejected > 0 && onRows && (
            <Button variant="link" className="remito__see" onClick={onRows}>
              {t(totals.rejected === 1 ? "remito.reviewRows.one" : "remito.reviewRows.other", { count: count(totals.rejected) })}
            </Button>
          )}
        </Figure>
        {median !== null && (
          <Figure label={t("remito.median")} value={formatFigure(signedPercent(median), language)} />
        )}
        {signedReport && (
          <Figure
            label={t("remito.anomalies")}
            value={count(signedReport.summary.anomalies)}
            tone={signedReport.summary.anomalies > 0 ? "warn" : undefined}
          >
            {onReport && (
              <Button variant="link" className="remito__see" onClick={onReport}>
                {t("remito.seeReport")}
              </Button>
            )}
          </Figure>
        )}
      </div>

      {comparison.kind === "first" && <p className="remito__plain">{t("remito.firstList", { supplier })}</p>}
      {comparison.kind === "pending" && <p className="remito__plain">{t("remito.willCompare", { date: formatDate(comparison.since) })}</p>}
      {comparison.kind === "loading" && <p className="remito__plain" role="status">{t("remito.comparing")}</p>}
      {report && changedSince && (
        <section className="remito__group" aria-labelledby="remito-changed">
          <h2 id="remito-changed" className="remito__heading">{t("remito.changed", { date: changedSince })}</h2>
          <ul className="remito__rows" aria-labelledby="remito-changed">
            <li><span>{t("remito.down")}</span><span className="remito__v remito__v--down">{count(report.summary.decreases)}</span></li>
            <li><span>{t("remito.new")}</span><span className="remito__v">{count(report.summary.new_products)}</span></li>
            <li><span>{t("remito.gone")}</span><span className="remito__v">{count(report.summary.discontinued)}</span></li>
          </ul>
        </section>
      )}

      {cheapest}

      {assumptions.length > 0 && (
        <section className="remito__group" aria-labelledby="remito-assumed">
          <h2 id="remito-assumed" className="remito__heading">{t("remito.assumed")}</h2>
          <ul className="remito__rows" aria-labelledby="remito-assumed">
            {assumptions.map((assumption) => (
              <li key={assumption.id}>
                <span>
                  {assumption.item}
                  {assumption.question && <small>{assumption.question}</small>}
                  {assumption.reused && <small className="remito__reused">{t("remito.reused")}</small>}
                  {assumption.warning && <small className="remito__warning">{assumption.warning}</small>}
                </span>
                {!signed && onChange && (
                  <Button variant="link" disabled={busy} aria-label={t("remito.changeFor", { item: assumption.item })} onClick={() => onChange(assumption)}>
                    {t("remito.change")}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {!signed && (
        <>
          {filePreview}
          {formatSummary && onOpenFormat && (
            <div className="approve-format-bar">
              <span>{t("format.approveBar", { summary: formatSummary })}</span>
              <Button variant="link" disabled={busy} onClick={onOpenFormat}>{t("formatStep.change")}</Button>
            </div>
          )}
          {markup}
          <div className="remito__footer">
            {onBack && <Button disabled={busy} onClick={onBack}>{t("remito.back")}</Button>}
            {onRows && <Button variant="link" onClick={onRows}>{t("remito.rows")}</Button>}
            <Button
              variant="primary"
              className="remito__sign"
              disabled={busy || signBlocked}
              loading={pending.isLoading("sign")}
              onClick={() => { pending.mark("sign"); onSign?.(); }}
            >
              {t("remito.sign")}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
