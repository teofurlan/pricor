import { useEffect } from "react";
import type { SessionState } from "../../shared/api/types";

interface Args {
  suspended: boolean;
  session: SessionState | null;
  busy: boolean;
  showDetail: boolean;
  showPreviewReport: boolean;
  showRemito: boolean;
  hasPreviewPage: boolean;
  closeRows(): void;
  closeReport(): void;
  approve(): Promise<boolean>;
}

/** Ctrl/Cmd+Enter: back from the row table or the report, or sign the remito. */
export function useApproveShortcut({
  suspended, session, busy, showDetail, showPreviewReport, showRemito, hasPreviewPage, closeRows, closeReport, approve,
}: Args) {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.key !== "Enter") return;
      const target = event.target as HTMLElement | null;
      if (
        target?.tagName === "TEXTAREA" ||
        suspended ||
        target?.closest?.(".assistant-panel, .assistant-drawer")
      ) {
        return;
      }
      if (showDetail && session && !session.approved && !busy) {
        event.preventDefault();
        closeRows();
      } else if (showPreviewReport && session && !session.approved && !busy) {
        event.preventDefault();
        closeReport();
      } else if (showRemito && hasPreviewPage && !busy) {
        event.preventDefault();
        void approve();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });
}
