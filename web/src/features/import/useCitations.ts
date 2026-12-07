import { useCallback, useEffect, type Dispatch, type MutableRefObject, type SetStateAction } from "react";
import type { ApiClient, MemoryApiClient } from "../../shared/api/client";
import type { AssistantCitation, PreviewFilter, SessionState } from "../../shared/api/types";
import type { ShellView } from "../../shared/ui/organisms/Sidebar";
import type { StepId } from "../../shared/ui/organisms/Stepper";
import type { usePreview } from "../../shared/lib/usePreview";
import type { PreviewFocusTarget } from "./PreviewTable";
import type { PendingCitationFilter } from "./types";

interface Args {
  api: ApiClient;
  memoryApi: MemoryApiClient | null;
  session: SessionState | null;
  view: ShellView;
  step: StepId;
  starting: boolean;
  hasActiveQueue: boolean;
  hasActiveQueueRef: MutableRefObject<boolean>;
  creatingImportRef: MutableRefObject<boolean>;
  sessionRef: MutableRefObject<SessionState | null>;
  mountedRef: MutableRefObject<boolean>;
  citationJumpRef: MutableRefObject<number>;
  workspaceIdentityKeyRef: MutableRefObject<string>;
  pendingCitationFilter: PendingCitationFilter | null;
  previewSetFilter: ReturnType<typeof usePreview>["setFilter"];
  remember(next: SessionState): void;
  run(action: () => Promise<void>): Promise<boolean>;
  setView: Dispatch<SetStateAction<ShellView>>;
  setStep: Dispatch<SetStateAction<StepId>>;
  setFormatOpen: Dispatch<SetStateAction<boolean>>;
  setMemoryOpen: Dispatch<SetStateAction<boolean>>;
  setAssistantOpen: Dispatch<SetStateAction<boolean>>;
  setGlobalAssistantOpen: Dispatch<SetStateAction<boolean>>;
  setHighlightedMemoryId: Dispatch<SetStateAction<string | null>>;
  setApproveTab: Dispatch<SetStateAction<"files" | "report">>;
  setRowsOpen: Dispatch<SetStateAction<boolean>>;
  setReportOpen: Dispatch<SetStateAction<boolean>>;
  setFocusPreviewTarget: Dispatch<SetStateAction<PreviewFocusTarget | null>>;
  setPendingCitationFilter: Dispatch<SetStateAction<PendingCitationFilter | null>>;
}

/** Following an assistant citation: whether it can be opened now, and the jump to the note, row or import it points at. */
export function useCitations({
  api, memoryApi, session, view, step, starting, hasActiveQueue, hasActiveQueueRef, creatingImportRef,
  sessionRef, mountedRef, citationJumpRef, workspaceIdentityKeyRef, pendingCitationFilter, previewSetFilter,
  remember, run, setView, setStep, setFormatOpen, setMemoryOpen, setAssistantOpen, setGlobalAssistantOpen,
  setHighlightedMemoryId, setApproveTab, setRowsOpen, setReportOpen, setFocusPreviewTarget, setPendingCitationFilter,
}: Args) {
  useEffect(() => {
    if (!pendingCitationFilter || view !== "upload" || step !== "preview") return;
    if (session?.id !== pendingCitationFilter.sessionId) return;
    previewSetFilter(pendingCitationFilter.filter, pendingCitationFilter.rowNumber);
    setPendingCitationFilter(null);
  }, [pendingCitationFilter, view, step, session?.id, previewSetFilter]);

  const canOpenCitation = useCallback(
    (citation: AssistantCitation): boolean => {
      if (citation.kind === "memory") return memoryApi !== null;
      if (citation.kind === "session_row") {
        const previewableRow = citation.row_status === "accepted" || citation.row_status === "rejected";
        return Boolean(
          previewableRow &&
            session &&
            citation.session_id === session.id &&
            (session.approved || session.status === "ready_for_preview"),
        );
      }
      if (citation.kind === "price_record" && citation.session_id) {
        if (session && citation.session_id === session.id) {
          return session.approved || session.status === "ready_for_preview";
        }
        // Only jump to another approved import when no unsaved import or upload is in progress.
        return !starting && !hasActiveQueue && (!session || session.approved);
      }
      return false;
    },
    [hasActiveQueue, memoryApi, session, starting],
  );

  const openCitation = useCallback(
    (citation: AssistantCitation) => {
      if (citation.kind === "memory" && memoryApi) {
        setFormatOpen(false);
        setAssistantOpen(false);
        setGlobalAssistantOpen(false);
        setHighlightedMemoryId(citation.memory_id);
        setMemoryOpen(true);
        return;
      }
      if (
        citation.kind === "session_row" &&
        (citation.row_status === "accepted" || citation.row_status === "rejected") &&
        session &&
        citation.session_id === session.id &&
        (session.approved || session.status === "ready_for_preview")
      ) {
        const nextFilter: PreviewFilter =
          citation.row_status === "rejected"
            ? { query: "", status: "rejected" }
            : { query: citation.supplier_code ?? "", status: "all" };
        citationJumpRef.current += 1;
        setGlobalAssistantOpen(false);
        setView("upload");
        setStep("preview");
        setReportOpen(false);
        setRowsOpen(true);
        setFocusPreviewTarget(
          citation.row_number !== null
            ? { sessionId: session.id, filter: nextFilter, rowNumber: citation.row_number }
            : null,
        );
        setPendingCitationFilter({
          sessionId: session.id,
          filter: nextFilter,
          rowNumber: citation.row_number,
        });
        return;
      }
      if (citation.kind === "price_record" && citation.session_id) {
        const wantsRow = citation.row_number !== null || Boolean(citation.supplier_code);
        const jumpToSession = (target: SessionState) => {
          setView("upload");
          if (wantsRow) {
            const nextFilter: PreviewFilter = { query: citation.supplier_code ?? "", status: "all" };
            setStep("preview");
            setReportOpen(false);
            setRowsOpen(true);
            setFocusPreviewTarget(
              citation.row_number !== null
                ? { sessionId: target.id, filter: nextFilter, rowNumber: citation.row_number }
                : null,
            );
            setPendingCitationFilter({
              sessionId: target.id,
              filter: nextFilter,
              rowNumber: citation.row_number,
            });
          } else if (target.approved) {
            setReportOpen(false);
            setStep("approve");
            setApproveTab("report");
          } else {
            setStep("preview");
            setRowsOpen(false);
            setReportOpen(true);
          }
        };

        if (session && citation.session_id === session.id && (session.approved || session.status === "ready_for_preview")) {
          citationJumpRef.current += 1;
          setGlobalAssistantOpen(false);
          jumpToSession(session);
          return;
        }
        if (
          !creatingImportRef.current &&
          !hasActiveQueueRef.current &&
          (!sessionRef.current || sessionRef.current.approved)
        ) {
          setGlobalAssistantOpen(false);
          const targetId = citation.session_id;
          const jumpId = ++citationJumpRef.current;
          const workspaceAtStart = workspaceIdentityKeyRef.current;
          void run(async () => {
            const loaded = await api.getImport(targetId);
            if (
              !mountedRef.current ||
              jumpId !== citationJumpRef.current ||
              workspaceAtStart !== workspaceIdentityKeyRef.current ||
              creatingImportRef.current ||
              hasActiveQueueRef.current ||
              (sessionRef.current !== null && !sessionRef.current.approved) ||
              !loaded.approved
            ) {
              return;
            }
            remember(loaded);
            jumpToSession(loaded);
          });
        }
      }
    },
    // Deliberately narrower than everything the body reads; kept exactly as it was in the wizard.
    [api, memoryApi, remember, run, session],
  );

  return { canOpenCitation, openCitation };
}
