import { useMemo } from "react";
import type { AssistantApiClient, ApiClient, MemoryApiClient, OutputFormatApiClient } from "../shared/api/client";
import type { AssistantCitation, AssistantScreen, OutputFormat, SessionState } from "../shared/api/types";
import { useI18n } from "../shared/i18n";
import { SideDrawer } from "../shared/ui/organisms/SideDrawer";
import type { ShellView } from "../shared/ui/organisms/Sidebar";
import type { StepId } from "../shared/ui/organisms/Stepper";
import { AssistantContainer } from "../containers/AssistantContainer";
import { MemoryPanelContainer } from "../containers/MemoryPanelContainer";
import { OutputFormatContainer } from "../containers/OutputFormatContainer";
import type { useDrawers } from "./useDrawers";

interface Props {
  drawers: ReturnType<typeof useDrawers>;
  dataReady: boolean;
  workspaceIdentityKey: string;
  formatApi: (ApiClient & OutputFormatApiClient) | null;
  memoryApi: (ApiClient & MemoryApiClient) | null;
  assistantApi: (ApiClient & AssistantApiClient) | null;
  onFormatChange(format: OutputFormat): void;
  view: ShellView;
  step: StepId;
  session: SessionState | null;
  canOpenCitation(citation: AssistantCitation): boolean;
  onOpenCitation(citation: AssistantCitation): void;
}

/** The format, notes and assistant drawers; each exists only when the API offers it and the data is ready. */
export function ShellDrawers({
  drawers, dataReady, workspaceIdentityKey, formatApi, memoryApi, assistantApi, onFormatChange,
  view, step, session, canOpenCitation, onOpenCitation,
}: Props) {
  const { t } = useI18n();
  const assistantScreen: AssistantScreen = useMemo(() => {
    if (view === "home") return "home";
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
      {formatApi && dataReady && (
        <SideDrawer
          open={drawers.formatOpen}
          label={t("format.drawerTitle")}
          closeLabel={t("format.drawerClose")}
          onClose={() => drawers.setFormatOpen(false)}
          className="format-drawer"
        >
          <OutputFormatContainer api={formatApi} onChange={onFormatChange} />
        </SideDrawer>
      )}
      {memoryApi && dataReady && (
        <MemoryPanelContainer
          key={`memory:${workspaceIdentityKey}`}
          api={memoryApi}
          open={drawers.memoryOpen}
          highlightedId={drawers.highlightedMemoryId}
          onClose={() => { drawers.setMemoryOpen(false); drawers.setHighlightedMemoryId(null); }}
          onMemoriesChange={drawers.setMemories}
        />
      )}
      {assistantApi && dataReady && (
        <AssistantContainer
          key={`assistant:${workspaceIdentityKey}`}
          api={assistantApi}
          open={drawers.globalAssistantOpen}
          onClose={() => drawers.setGlobalAssistantOpen(false)}
          screen={assistantScreen}
          sessionId={view === "home" ? null : session?.id ?? null}
          supplierName={view === "home" ? null : session?.supplier_name ?? null}
          fileName={view === "home" ? null : session?.file_name ?? null}
          canOpenCitation={canOpenCitation}
          onOpenCitation={onOpenCitation}
        />
      )}
    </>
  );
}
