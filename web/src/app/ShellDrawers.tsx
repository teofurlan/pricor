import { useMemo } from "react";
import type { AssistantApiClient, ApiClient, ComparisonApiClient, MemoryApiClient } from "../shared/api/client";
import type { AssistantCitation, AssistantScreen, ComparisonRateChoice, SavedComparedProduct, SessionState } from "../shared/api/types";
import type { ShellView } from "../shared/ui/organisms/Sidebar";
import type { StepId } from "../shared/ui/organisms/Stepper";
import { AssistantContainer } from "../features/assistant";
import { MemoryPanelContainer } from "../features/memory";
import type { useDrawers } from "./useDrawers";

interface Props {
  drawers: ReturnType<typeof useDrawers>;
  dataReady: boolean;
  workspaceIdentityKey: string;
  memoryApi: (ApiClient & MemoryApiClient) | null;
  assistantApi: (ApiClient & AssistantApiClient) | null;
  savedSuppliers?: string[];
  suppliersRefreshVersion?: number;
  onMemoriesMutated?: () => void;
  view: ShellView;
  step: StepId;
  session: SessionState | null;
  comparisonRate?: ComparisonRateChoice;
  canOpenCitation(citation: AssistantCitation): boolean;
  onOpenCitation(citation: AssistantCitation): void;
  comparisonApi: ComparisonApiClient | null;
  onCompared(): void;
  onOpenCompared(product: SavedComparedProduct): void;
}

/** The notes and assistant drawers; each exists only when the API offers it and the data is ready. */
export function ShellDrawers({
  drawers, dataReady, workspaceIdentityKey, memoryApi, assistantApi, savedSuppliers = [],
  suppliersRefreshVersion = 0, onMemoriesMutated,
  view, step, session, comparisonRate, canOpenCitation, onOpenCitation, comparisonApi, onCompared, onOpenCompared,
}: Props) {
  const assistantScreen: AssistantScreen = useMemo(() => {
    if (view === "home") return "home";
    if (view === "suppliers") return "suppliers";
    if (view === "comparison") return "comparison";
    if (view === "format") return "output_format";
    if (view === "settings") return "settings";
    if (step === "upload") return "upload";
    if (step === "header") return "header";
    if (step === "columns") return "roles";
    if (step === "questions") return session?.status === "fx_rate_required" ? "fx" : "questions";
    if (step === "approve" || session?.approved) return "approved";
    if (step === "preview") return "preview";
    return "other";
  }, [view, step, session?.status, session?.approved]);
  return (
    <>
      {memoryApi && dataReady && (
        <MemoryPanelContainer
          key={`memory:${workspaceIdentityKey}`}
          api={memoryApi}
          open={drawers.memoryOpen}
          savedSuppliers={savedSuppliers}
          initialSupplier={drawers.memoryInitialSupplier}
          refreshVersion={suppliersRefreshVersion}
          highlightedId={drawers.highlightedMemoryId}
          onClose={() => {
            drawers.setMemoryOpen(false);
            drawers.setHighlightedMemoryId(null);
            drawers.setMemoryInitialSupplier(null);
          }}
          onMemoriesChange={(next) => {
            drawers.setMemories(next);
            if (drawers.memoryOpen) onMemoriesMutated?.();
          }}
        />
      )}
      {assistantApi && dataReady && (
        <AssistantContainer
          key={`assistant:${workspaceIdentityKey}`}
          api={assistantApi}
          open={drawers.globalAssistantOpen}
          onClose={() => drawers.setGlobalAssistantOpen(false)}
          screen={assistantScreen}
          sessionId={view !== "upload" ? null : session?.id ?? null}
          supplierName={view !== "upload" ? null : session?.supplier_name ?? null}
          fileName={view !== "upload" ? null : session?.file_name ?? null}
          comparisonRate={view === "comparison" ? comparisonRate : undefined}
          canOpenCitation={canOpenCitation}
          onOpenCitation={onOpenCitation}
          comparisonApi={comparisonApi}
          onCompared={onCompared}
          onOpenCompared={view === "comparison" ? undefined : onOpenCompared}
        />
      )}
    </>
  );
}
