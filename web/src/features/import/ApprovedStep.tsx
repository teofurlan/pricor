import type { ReactNode } from "react";
import type { ApiClient, ExportFile, ExportSheet } from "../../shared/api/client";
import type { PreviewPage, SessionState } from "../../shared/api/types";
import { Button } from "../../shared/ui/atoms/Button";
import { useI18n } from "../../shared/i18n";
import { DownloadList, type DownloadLinks } from "../../components/molecules/DownloadList";
import { SaveNoteOffer } from "../../components/molecules/RememberSuggestion";
import { SignInNudge } from "../../components/molecules/SignInNudge";
import { PriceChanges } from "../../containers/PriceChanges";
import { SheetPreview } from "./ApprovePanel";
import { RemitoSummary, type Assumption, type Comparison } from "./RemitoSummary";
import type { QueueItem } from "./UploadQueueTray";

interface Props {
  api: ApiClient;
  session: SessionState;
  page: PreviewPage | null;
  /** Shown while the preview page is loading. */
  loading: ReactNode;
  busy: boolean;
  links: DownloadLinks;
  /** Offer to save the file's note as a memory; absent when no memory client is wired. */
  onSaveNote?: () => Promise<string | null>;
  showSignInNudge: boolean;
  onDismissSignInNudge: () => void;
  queue: QueueItem[] | null;
  queueIndex: number;
  onImportFrom: (queue: QueueItem[], index: number) => Promise<boolean>;
  onHome: () => void;
  comparison: Comparison;
  assumptions: Assumption[];
  tab: "files" | "report";
  onTabChange: (tab: "files" | "report") => void;
  sheets: Partial<Record<ExportFile, ExportSheet>>;
}

/** The approve step after signing: downloads, what comes next in a queue, the remito, and the sheets and report tabs. */
export function ApprovedStep({
  api,
  session,
  page,
  loading,
  busy,
  links,
  onSaveNote,
  showSignInNudge,
  onDismissSignInNudge,
  queue,
  queueIndex,
  onImportFrom,
  onHome,
  comparison,
  assumptions,
  tab,
  onTabChange,
  sheets,
}: Props) {
  const { t } = useI18n();
  if (!page) return <>{loading}</>;
  return (
    <div className="stack">
      <section className="remito__done" aria-label={t("remito.downloads")}>
        <DownloadList links={links} />
        {onSaveNote && session.note?.trim() && <SaveNoteOffer key={session.id} supplier={session.supplier_name} onSave={onSaveNote} />}
        {showSignInNudge && <SignInNudge embedded onDismiss={onDismissSignInNudge} />}
        <div className="actions">
          {queue &&
            (queue.some((item) => item.status === "pending") ? (
              <Button variant="primary" disabled={busy} onClick={() => void onImportFrom(queue, queueIndex + 1)}>
                {t("queue.next", { next: queue.findIndex((item, position) => position > queueIndex && item.status === "pending") + 1, total: queue.length })}
              </Button>
            ) : (
              <Button variant="primary" onClick={() => onImportFrom(queue, queue.length)}>{t("queue.summaryButton")}</Button>
            ))}
          <Button variant={queue ? "quiet" : "primary"} onClick={onHome}>{t("remito.home")}</Button>
        </div>
      </section>
      <RemitoSummary
        totals={page.totals}
        supplier={session.supplier_name}
        comparison={comparison}
        assumptions={assumptions}
        signed
        onReport={() => onTabChange("report")}
      />
      <div className="approve-tabs" role="tablist" aria-label={t("approve.tabs")}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "files"}
          className={`button approve-tab${tab === "files" ? " approve-tab--active" : ""}`}
          onClick={() => onTabChange("files")}
        >
          {t("approve.tab.files")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "report"}
          className={`button approve-tab${tab === "report" ? " approve-tab--active" : ""}`}
          onClick={() => onTabChange("report")}
        >
          {t("approve.tab.report")}
        </button>
      </div>
      {tab === "files" && sheets.products && sheets.products.header.length > 0 && <SheetPreview sheet={sheets.products} file="products" />}
      {tab === "files" && sheets.rejected && sheets.rejected.header.length > 0 && <SheetPreview sheet={sheets.rejected} file="rejected" />}
      <div role="tabpanel" hidden={tab !== "report"}>
        <PriceChanges key={session.id} api={api} sessionId={session.id} supplierName={session.supplier_name} />
      </div>
    </div>
  );
}
