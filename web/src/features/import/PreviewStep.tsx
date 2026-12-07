import type { ComponentProps, ReactNode } from "react";
import type { ApiClient } from "../../shared/api/client";
import type { ResolveRowsInput, ResolveRowsResult, SessionState } from "../../shared/api/types";
import { Button } from "../../shared/ui/atoms/Button";
import { useI18n } from "../../shared/i18n";
import type { usePreview } from "../../shared/lib/usePreview";
import { PriceChanges } from "../../containers/PriceChanges";
import { CountsSummary } from "./CountsSummary";
import { FxPanel } from "./FxPanel";
import { PreviewTable, type PreviewFocusTarget } from "./PreviewTable";
import { RejectedList } from "./RejectedList";

interface RowsProps {
  api: ApiClient;
  session: SessionState;
  preview: ReturnType<typeof usePreview>;
  /** Shown while the first page of rows is loading. */
  loading: ReactNode;
  busy: boolean;
  restoringIgnored: boolean;
  rateChanged: boolean;
  resolutionNotice: string | null;
  planRevision: string;
  focusTarget: PreviewFocusTarget | null;
  onFocusRowConsumed: () => void;
  onManualRate: (rate: string) => void;
  onRefreshRate: () => void;
  onRestoreIgnored: () => void;
  onLoadRowContext: NonNullable<ComponentProps<typeof PreviewTable>["onLoadRowContext"]>;
  onResolveRows: (input: ResolveRowsInput) => Promise<ResolveRowsResult>;
  onBack: () => void;
}

/** The preview step's detail view: every row with its status, and the rejected ones. */
export function PreviewStep({
  api,
  session,
  preview,
  loading,
  busy,
  restoringIgnored,
  rateChanged,
  resolutionNotice,
  planRevision,
  focusTarget,
  onFocusRowConsumed,
  onManualRate,
  onRefreshRate,
  onRestoreIgnored,
  onLoadRowContext,
  onResolveRows,
  onBack,
}: RowsProps) {
  const { t } = useI18n();
  if (!preview.page) return <>{loading}</>;
  return (
    <div className="stack">
      <CountsSummary
        totals={preview.page.totals}
        onRestoreIgnored={!session.approved && api.resolveRows ? onRestoreIgnored : undefined}
        busy={restoringIgnored}
      />
      {session.fx && (
        <FxPanel fx={session.fx} busy={busy} onManual={onManualRate} onRefresh={onRefreshRate} readOnly={session.approved} />
      )}
      {rateChanged && !preview.loading && (
        <p role="status" className="fx__updated">{t("preview.rateUpdated")}</p>
      )}
      {resolutionNotice && !preview.loading && (
        <p role="status" className="fx__updated">{resolutionNotice}</p>
      )}
      <PreviewTable
        page={preview.page}
        busy={preview.loading}
        onPage={(offset) => void preview.load(offset)}
        fx={session.fx ?? null}
        filter={preview.filter}
        onFilter={preview.setFilter}
        readOnly={session.approved}
        revision={planRevision}
        pageIdentity={preview.pageIdentity}
        focusTarget={focusTarget}
        onFocusRowConsumed={onFocusRowConsumed}
        onLoadRowContext={api.getRowContext ? onLoadRowContext : undefined}
        onResolveRows={!session.approved && api.resolveRows ? onResolveRows : undefined}
      />
      <section className="stack">
        <h2 className="subtitle">{t("rejected.title", { count: preview.page.totals.rejected })}</h2>
        <RejectedList rows={preview.page.totals.rejected_rows} />
      </section>
      <div className="actions">
        <Button variant="primary" onClick={onBack}>
          {t("remito.rowsBack")}
        </Button>
      </div>
    </div>
  );
}

/** The preview step's price-changes report view. */
export function PreviewReport({ api, session, onBack }: { api: ApiClient; session: SessionState; onBack: () => void }) {
  const { t } = useI18n();
  return (
    <div className="stack">
      <PriceChanges key={session.id} api={api} sessionId={session.id} supplierName={session.supplier_name} />
      <div className="actions">
        <Button variant="primary" onClick={onBack}>
          {t("remito.rowsBack")}
        </Button>
      </div>
    </div>
  );
}
