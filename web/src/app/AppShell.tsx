import { useCallback, useRef, useState } from "react";
import type { ApiClient, AssistantApiClient, MemoryApiClient, OutputFormatApiClient, SampleApiClient, StoreUpdateApiClient, SupplierManagementApiClient, SupplierMarkupApiClient, SuppliersApiClient } from "../shared/api/client";
import { ImportFlow, useImportFlow, type ImportShellPort } from "../features/import";
import { Sidebar, type ShellView } from "../shared/ui/organisms/Sidebar";
import { OutputFormatContainer } from "../features/export";
import { HomeContainer } from "../features/home";
import { SuppliersContainer } from "../features/suppliers";
import { handoffExpected } from "../shared/lib/handoff";
import { useI18n } from "../shared/i18n";
import { AccountAlerts, AccountDialogs } from "./AccountNotices";
import { FormatView } from "./FormatView";
import { ShellDrawers } from "./ShellDrawers";
import { useDrawers, useSidebarCollapsed } from "./useDrawers";
import { useExportNudge } from "./useExportNudge";
import { useFunnel } from "./useFunnel";
import { leaveToLanding } from "../shared/lib/leaveToLanding";
import { SidebarAccount } from "../shared/ui/organisms/SidebarAccount";
import { useAccountDialogFocus, useGoogleAccount, useGoogleNotices } from "./useGoogleAccount";
import { useOutputFormat } from "./useOutputFormat";
import { useWorkspaceLink } from "./useWorkspaceLink";

const PRODUCTS_DOWNLOAD = /\/imports\/[^/?#]+\/export(?:[?#]|$)/;

/** The app around the import flow: sidebar, drawers, home, the output format, the workspace and Google account, and the funnel events. */
export function AppShell({ api }: { api: ApiClient }) {
  const { t } = useI18n();
  const citationJumpRef = useRef(0);
  const track = useFunnel(api);
  const workspace = useWorkspaceLink({ api, citationJumpRef });
  const nudge = useExportNudge(workspace.anonymousHosted);
  const { dataReady } = workspace;
  const [expectsHandoff] = useState(handoffExpected);
  // Home needs the activity endpoint; without it the app is the upload flow, as before.
  const [view, setView] = useState<ShellView>(() => (api.activity && !expectsHandoff ? "home" : "upload"));
  const drawers = useDrawers();
  const [sidebarCollapsed, toggleSidebar] = useSidebarCollapsed();
  const assistantApi = typeof (api as Partial<AssistantApiClient>).askAssistant === "function" ? (api as ApiClient & AssistantApiClient) : null;
  const memoryApi = "listMemories" in api ? (api as ApiClient & MemoryApiClient) : null;
  const sampleApi = typeof (api as Partial<SampleApiClient>).listSamples === "function" ? (api as ApiClient & SampleApiClient) : null;
  const suppliersApi = typeof (api as Partial<SuppliersApiClient>).listSuppliers === "function" ? (api as ApiClient & SuppliersApiClient) : null;
  const supplierMgmtApi = typeof (api as Partial<SupplierManagementApiClient>).listSupplierDetails === "function" ? (api as ApiClient & SupplierManagementApiClient) : null;
  const markupApi = typeof (api as Partial<SupplierMarkupApiClient>).getSupplierMarkup === "function" ? (api as ApiClient & SupplierMarkupApiClient) : null;
  const storeApi = typeof (api as Partial<StoreUpdateApiClient>).matchStore === "function" ? (api as ApiClient & StoreUpdateApiClient) : null;
  const formatApi = "getOutputFormat" in api ? (api as ApiClient & OutputFormatApiClient) : null;
  const [suppliersRefreshVersion, setSuppliersRefreshVersion] = useState(0);
  const [notesRefreshVersion, setNotesRefreshVersion] = useState(0);
  const { setSavedFormat, sidebarFormatHint, approveFormatSummary, pricedMarkup } = useOutputFormat({ formatApi, dataReady });
  const notices = useGoogleNotices();
  const formatDirtyRef = useRef(false);
  const trackFormatDirty = useCallback((dirty: boolean) => { formatDirtyRef.current = dirty; }, []);
  // The way out of the Format view that waits for the discard/stay answer.
  const [pendingLeave, setPendingLeave] = useState<(() => void) | null>(null);

  // The Format view was opened from the store price review of a signed list, which has a way back.
  const [backToReview, setBackToReview] = useState(false);

  const port: ImportShellPort = {
    dataReady,
    whenWorkspaceReady: workspace.whenWorkspaceReady,
    workspaceLink: workspace.workspaceLink,
    workspaceIdentityKeyRef: workspace.workspaceIdentityKeyRef,
    view, setView, expectsHandoff, track, citationJumpRef,
    suspendShortcuts: drawers.globalAssistantOpen,
    exportNudge: {
      scopeRef: nudge.scopeRef,
      showSignIn: workspace.anonymousHosted && nudge.visible,
      hide: nudge.hide,
      trigger: nudge.trigger,
      dismiss: nudge.dismiss,
    },
    account: {
      conflict: notices.googleConflict,
      conflictRef: notices.googleConflictRef,
      resetNotices: () => {
        notices.setGoogleError(false);
        notices.setGooglePasswordEmail(null);
      },
    },
    apis: { memory: memoryApi, sample: sampleApi, suppliers: suppliersApi, supplierMarkup: markupApi, storeUpdate: storeApi },
    memories: drawers.memories,
    setMemories: drawers.setMemories,
    suppliersRefreshVersion,
    drawers: {
      assistantOpen: drawers.assistantOpen,
      onAssistantOpenChange: drawers.handleAssistantOpenChange,
      openGeneralAssistant: assistantApi ? drawers.toggleGlobalAssistantDrawer : undefined,
      setAssistantOpen: drawers.setAssistantOpen,
      setMemoryOpen: drawers.setMemoryOpen,
      setGlobalAssistantOpen: drawers.setGlobalAssistantOpen,
      setHighlightedMemoryId: drawers.setHighlightedMemoryId,
    },
    format: {
      summary: formatApi ? approveFormatSummary : undefined,
      open: formatApi ? () => navigate("format") : undefined,
      pricedMarkup,
    },
  };
  const flow = useImportFlow({ api, port });
  const google = useGoogleAccount({
    workspaceApi: workspace.workspaceApi, formatApi, flow, notices, citationJumpRef,
    workspaceLinkRef: workspace.workspaceLinkRef,
    setWorkspaceLink: workspace.setWorkspaceLink,
    setWorkspaceAccount: workspace.setWorkspaceAccount,
    setWorkspaceEpoch: workspace.setWorkspaceEpoch,
    setGlobalAssistantOpen: drawers.setGlobalAssistantOpen,
    setSavedFormat,
  });
  const { switchDialogRef, googleConflictDialogRef } = useAccountDialogFocus(workspace.switchPrompt, notices.googleConflict);

  /** Runs `leave` now, or asks first when it would drop unsaved format edits. */
  function guardFormatLeave(leave: () => void) {
    if (view === "format" && formatDirtyRef.current) setPendingLeave(() => leave);
    else leave();
  }

  function navigate(target: ShellView) {
    if (target === "suppliers" && supplierMgmtApi) {
      drawers.setAssistantOpen(false);
      setView("suppliers");
      return;
    }
    if (target === "format") {
      setPendingLeave(null);
      goTo(target);
      return;
    }
    guardFormatLeave(() => goTo(target));
  }

  function goTo(target: ShellView) {
    citationJumpRef.current += 1;
    if (target === "home" && api.activity) {
      nudge.hide();
      flow.leaveForHome();
      drawers.setAssistantOpen(false);
      setView("home");
      return;
    }
    if (target === "suppliers" && supplierMgmtApi) {
      drawers.setAssistantOpen(false);
      setView("suppliers");
      return;
    }
    if (target === "format") {
      drawers.setAssistantOpen(false);
      if (view !== "format") setBackToReview(view === "upload" && flow.step === "approve" && flow.approveTab === "store");
      setView("format");
      return;
    }
    // Coming back to an import in progress, or to the store price review, resumes it; only the Home upload button starts a new file.
    setView("upload");
    if (!flow.hasUnsavedWork && !(view === "format" && backToReview)) flow.select("upload");
  }

  /** The explicit "new file" action: it asks before discarding an import in progress. */
  function startNewFile() {
    citationJumpRef.current += 1;
    setView("upload");
    flow.select("upload");
  }

  /** Ends the session and returns to the landing, asking first about unsaved format edits. */
  function signOut() {
    return new Promise<void>((resolve, reject) => {
      const leave = () => {
        workspace.workspaceApi!.signOut!().then(() => { leaveToLanding(); resolve(); }, reject);
      };
      if (view === "format" && formatDirtyRef.current) {
        resolve();
        setPendingLeave(() => leave);
      } else leave();
    });
  }

  const keepWorkspace = () => { workspace.setSwitchPrompt(false); workspace.continueWithWorkspace(); };

  return (
    // A click on a products download link (single file) counts as a download; the link itself is untouched.
    <div className={`shell${sidebarCollapsed ? " shell--collapsed" : ""}`} onClick={(event) => {
      const link = (event.target as HTMLElement).closest?.("a[href]");
      if (link && PRODUCTS_DOWNLOAD.test(link.getAttribute("href") ?? "")) {
        track("downloaded");
        nudge.trigger();
      }
    }}>
      <Sidebar
        view={view}
        onNavigate={navigate}
        showSuppliers={supplierMgmtApi !== null}
        showFormat={formatApi !== null}
        formatHint={sidebarFormatHint}
        onOpenNotes={memoryApi ? drawers.openNotesDrawer : undefined}
        notesCount={drawers.memories.length}
        onOpenAssistant={assistantApi ? drawers.toggleGlobalAssistantDrawer : undefined}
        assistantOpen={drawers.globalAssistantOpen}
        collapsed={sidebarCollapsed}
        onToggleCollapse={toggleSidebar}
        account={workspace.workspaceAccount && workspace.workspaceApi?.signOut ? (
          <SidebarAccount email={workspace.workspaceAccount.email} collapsed={sidebarCollapsed} onSignOut={signOut} />
        ) : undefined}
      />
      <ShellDrawers
        drawers={drawers}
        dataReady={dataReady}
        workspaceIdentityKey={workspace.workspaceIdentityKey}
        memoryApi={memoryApi}
        assistantApi={assistantApi}
        savedSuppliers={flow.savedSuppliers}
        suppliersRefreshVersion={suppliersRefreshVersion}
        onMemoriesMutated={() => setNotesRefreshVersion((n) => n + 1)}
        view={view}
        step={flow.step}
        session={flow.session}
        canOpenCitation={flow.canOpenCitation}
        onOpenCitation={(citation) => {
          // A note opens over the current view; every other citation leaves it.
          if (citation.kind === "memory") flow.openCitation(citation);
          else guardFormatLeave(() => flow.openCitation(citation));
        }}
      />
      <div className="main">
        {workspace.anonymousHosted && (
          <header className="app-topbar">
            <p className="app-topbar__note">{t("nudge.anonymousLine")}</p>
            <a className="app-topbar__signin" href="/ingresar">{t("nudge.signIn")}</a>
          </header>
        )}
        {view === "home" ? (
          <HomeContainer
            api={api}
            dataReady={dataReady}
            onUpload={startNewFile}
            onOpenFormat={formatApi ? () => navigate("format") : undefined}
            onOpenSuppliers={supplierMgmtApi ? () => navigate("suppliers") : undefined}
            formatHint={sidebarFormatHint}
          />
        ) : view === "suppliers" && supplierMgmtApi ? (
          <SuppliersContainer
            key={`suppliers:${workspace.workspaceIdentityKey}`}
            api={supplierMgmtApi}
            markupApi={markupApi}
            dataReady={dataReady}
            refreshVersion={notesRefreshVersion}
            onUpload={startNewFile}
            onSuppliersChanged={() => setSuppliersRefreshVersion((n) => n + 1)}
            onOpenNotesForSupplier={memoryApi ? drawers.openNotesForSupplier : undefined}
          />
        ) : view === "format" && formatApi ? (
          <FormatView
            onBack={backToReview ? () => navigate("upload") : undefined}
            leaving={pendingLeave && {
              onDiscard: () => { setPendingLeave(null); formatDirtyRef.current = false; pendingLeave(); },
              onStay: () => setPendingLeave(null),
            }}
          >
            {dataReady && <OutputFormatContainer key={workspace.workspaceIdentityKey} api={formatApi} onChange={setSavedFormat} onDirtyChange={trackFormatDirty} />}
          </FormatView>
        ) : (
          <ImportFlow
            flow={flow}
            onHome={() => navigate("home")}
            slots={{
              afterErrors: <AccountAlerts googleError={notices.googleError} googlePasswordEmail={notices.googlePasswordEmail} />,
              beforeUpload: (
                <AccountDialogs
                  busy={flow.busy}
                  onUpload={flow.step === "upload"}
                  switchPrompt={workspace.switchPrompt}
                  switchDialogRef={switchDialogRef}
                  onKeepWorkspace={keepWorkspace}
                  onSwitchWorkspace={() => { workspace.setSwitchPrompt(false); void workspace.claimThenContinue(); }}
                  googleConflict={notices.googleConflict}
                  googleConflictDialogRef={googleConflictDialogRef}
                  onResolveConflict={(resolution) => void google.handleGoogleCredential(notices.googleConflict!.credential, resolution)}
                  onCancelConflict={() => notices.updateGoogleConflict(null)}
                  workspaceLink={workspace.workspaceLink}
                  workspaceAccount={workspace.workspaceAccount}
                  googleClientId={workspace.googleClientId}
                  onGoogleCredential={(credential) => void google.handleGoogleCredential(credential, "auto")}
                  onUnlinkGoogle={() => void google.handleUnlinkGoogle()}
                />
              ),
            }}
          />
        )}
      </div>
    </div>
  );
}
