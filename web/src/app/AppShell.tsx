import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiClient, AssistantApiClient, ComparisonApiClient, MemoryApiClient, OutputFormatApiClient, PreferencesApiClient, SampleApiClient, StandardColumnsApiClient, StoreUpdateApiClient, SupplierManagementApiClient, SupplierMarkupApiClient, SuppliersApiClient } from "../shared/api/client";
import type { AssistantCitation, ComparedCost, ComparisonRateChoice } from "../shared/api/types";
import { ImportFlow, useImportFlow, type ImportShellPort } from "../features/import";
import { Sidebar, type ShellView } from "../shared/ui/organisms/Sidebar";
import { OutputFormatContainer } from "../features/export";
import { AccountSettings, DeletedNotice, type Deleted } from "../features/account";
import { ComparisonContainer } from "../features/comparison";
import { HomeContainer } from "../features/home";
import { SuppliersContainer } from "../features/suppliers";
import { handoffExpected } from "../shared/lib/handoff";
import { useI18n } from "../shared/i18n";
import { AccountAlerts, AccountDialogs } from "./AccountNotices";
import { FormatView } from "./FormatView";
import { ShellDrawers } from "./ShellDrawers";
import { useAccountPreferences } from "./useAccountPreferences";
import { useDrawers, useSidebarCollapsed } from "./useDrawers";
import { useExportNudge } from "./useExportNudge";
import { useFunnel } from "./useFunnel";
import { leaveToLanding } from "../shared/lib/leaveToLanding";
import { SidebarAccount } from "../shared/ui/organisms/SidebarAccount";
import { useAccountDialogFocus, useGoogleAccount, useGoogleNotices } from "./useGoogleAccount";
import { useOutputFormat } from "./useOutputFormat";
import { rememberSignedIn } from "./signInNudge";
import { useWorkspaceLink } from "./useWorkspaceLink";

/** The address the landing's account menu links to. */
const SETTINGS_HASH = "#perfil";
const PRODUCTS_DOWNLOAD = /\/imports\/[^/?#]+\/export(?:[?#]|$)/;

/** The row of an approved list behind a cost, as the assistant cites it: the import flow opens both. */
const rowCitation = (cost: ComparedCost, supplierCode: string | null = null, supplier: string | null = null): AssistantCitation => ({
  id: `${cost.import_id}:${cost.row_number}`,
  kind: "price_record",
  label: "",
  detail: "",
  supplier_name: supplier,
  session_id: cost.import_id,
  file_name: cost.file_name,
  sheet_name: null,
  row_number: cost.row_number,
  supplier_code: supplierCode,
  plan_version: null,
  memory_id: null,
});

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
  const [view, setView] = useState<ShellView>(() => {
    if (window.location.hash === SETTINGS_HASH) return "settings";
    return api.activity && !expectsHandoff ? "home" : "upload";
  });
  useEffect(() => {
    if (window.location.hash === SETTINGS_HASH) window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }, []);
  const drawers = useDrawers();
  const [comparisonRate, setComparisonRate] = useState<ComparisonRateChoice>();
  const [comparedInChat, setComparedInChat] = useState(0);
  const [sidebarCollapsed, toggleSidebar] = useSidebarCollapsed();
  const assistantApi = typeof (api as Partial<AssistantApiClient>).askAssistant === "function" ? (api as ApiClient & AssistantApiClient) : null;
  const memoryApi = "listMemories" in api ? (api as ApiClient & MemoryApiClient) : null;
  const sampleApi = typeof (api as Partial<SampleApiClient>).listSamples === "function" ? (api as ApiClient & SampleApiClient) : null;
  const suppliersApi = typeof (api as Partial<SuppliersApiClient>).listSuppliers === "function" ? (api as ApiClient & SuppliersApiClient) : null;
  const supplierMgmtApi = typeof (api as Partial<SupplierManagementApiClient>).listSupplierDetails === "function" ? (api as ApiClient & SupplierManagementApiClient) : null;
  const comparisonApi = suppliersApi && typeof (api as Partial<ComparisonApiClient>).compareProducts === "function"
    ? (api as ApiClient & ComparisonApiClient & SuppliersApiClient)
    : null;
  const markupApi = typeof (api as Partial<SupplierMarkupApiClient>).getSupplierMarkup === "function" ? (api as ApiClient & SupplierMarkupApiClient) : null;
  const standardColumnsApi = typeof (api as Partial<StandardColumnsApiClient>).getStandardColumns === "function" ? (api as ApiClient & StandardColumnsApiClient) : null;
  const storeApi = typeof (api as Partial<StoreUpdateApiClient>).matchStore === "function" ? (api as ApiClient & StoreUpdateApiClient) : null;
  const formatApi = "getOutputFormat" in api ? (api as ApiClient & OutputFormatApiClient) : null;
  const [suppliersRefreshVersion, setSuppliersRefreshVersion] = useState(0);
  const [notesRefreshVersion, setNotesRefreshVersion] = useState(0);
  const { setSavedFormat, sidebarFormatHint, approveFormatSummary, pricedMarkup } = useOutputFormat({ formatApi, dataReady });
  const preferencesApi = typeof (api as Partial<PreferencesApiClient>).getPreferences === "function" ? (api as ApiClient & PreferencesApiClient) : null;
  const { preferencesFailed } = useAccountPreferences({ api: preferencesApi, dataReady, email: workspace.workspaceAccount?.email ?? null });
  const notices = useGoogleNotices();
  const formatDirtyRef = useRef(false);
  const trackFormatDirty = useCallback((dirty: boolean) => { formatDirtyRef.current = dirty; }, []);
  // The way out of the Format view that waits for the discard/stay answer.
  const [pendingLeave, setPendingLeave] = useState<(() => void) | null>(null);

  // The Format view was opened from the store price review of a signed list, which has a way back.
  const [backToReview, setBackToReview] = useState(false);
  const [deleted, setDeleted] = useState<Deleted | null>(null);
  // A link from Home to one compared product; any other way into the section starts at its top.
  const [comparedProduct, setComparedProduct] = useState<string | null>(null);
  // A sign-out that waited for the discard answer fails with its menu already closed, so the shell says it.
  const [signOutFailed, setSignOutFailed] = useState(false);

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
        notices.setGoogleTerms(null);
      },
    },
    apis: { memory: memoryApi, sample: sampleApi, suppliers: suppliersApi, standardColumns: standardColumnsApi, supplierMarkup: markupApi, storeUpdate: storeApi },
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
  const { switchDialogRef, googleConflictDialogRef, googleTermsDialogRef } = useAccountDialogFocus(workspace.switchPrompt, notices.googleConflict, notices.googleTerms);

  /** Runs `leave` now, or asks first when it would drop unsaved format edits. */
  function guardFormatLeave(leave: () => void) {
    if (view === "format" && formatDirtyRef.current) setPendingLeave(() => leave);
    else leave();
  }

  function navigate(target: ShellView) {
    if (target === "format") {
      setPendingLeave(null);
      goTo(target);
      return;
    }
    guardFormatLeave(() => goTo(target));
  }

  function goTo(target: ShellView) {
    setSignOutFailed(false);
    setComparedProduct(null);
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
    if (target === "comparison" && comparisonApi) {
      flow.leaveForHome(); // an old error of the import is not about this section
      drawers.setAssistantOpen(false);
      setView("comparison");
      return;
    }
    if (target === "settings") {
      nudge.hide();
      drawers.setAssistantOpen(false);
      setView("settings");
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

  function openComparedProduct(id: string) {
    goTo("comparison");
    setComparedProduct(id);
  }

  /** The explicit "new file" action: it asks before discarding an import in progress. */
  function startNewFile() {
    citationJumpRef.current += 1;
    setView("upload");
    flow.select("upload");
  }

  /** Ends the session and returns to the landing, asking first about unsaved format edits. */
  async function signOut() {
    setSignOutFailed(false);
    const leave = async () => {
      await workspace.workspaceApi!.signOut!();
      rememberSignedIn(false);
      leaveToLanding();
    };
    if (view !== "format" || !formatDirtyRef.current) return leave();
    setPendingLeave(() => () => {
      leave().catch(() => {
        formatDirtyRef.current = true; // the edits are still on screen
        setSignOutFailed(true);
      });
    });
  }

  // Nothing under the shell can load any more, so the notice takes its place.
  if (deleted) return <DeletedNotice what={deleted} />;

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
        showComparison={comparisonApi !== null}
        showFormat={formatApi !== null}
        formatHint={sidebarFormatHint}
        onOpenNotes={memoryApi ? drawers.openNotesDrawer : undefined}
        notesCount={drawers.memories.length}
        onOpenAssistant={assistantApi ? drawers.toggleGlobalAssistantDrawer : undefined}
        assistantOpen={drawers.globalAssistantOpen}
        collapsed={sidebarCollapsed}
        onToggleCollapse={toggleSidebar}
        account={dataReady && (
          <SidebarAccount
            email={workspace.workspaceAccount?.email ?? null}
            collapsed={sidebarCollapsed}
            current={view === "settings"}
            onOpenSettings={() => navigate("settings")}
            onSignOut={signOut}
          />
        )}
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
        comparisonRate={comparisonRate}
        canOpenCitation={(citation) =>
          citation.kind === "comparison" ? comparisonApi !== null && view !== "comparison" : flow.canOpenCitation(citation)}
        onOpenCitation={(citation) => {
          if (citation.kind === "comparison") {
            drawers.setGlobalAssistantOpen(false);
            navigate("comparison");
            return;
          }
          // A note opens over the current view; every other citation leaves it.
          if (citation.kind === "memory") flow.openCitation(citation);
          else guardFormatLeave(() => flow.openCitation(citation));
        }}
        comparisonApi={comparisonApi}
        onCompared={() => setComparedInChat((n) => n + 1)}
        onOpenCompared={({ id }) => {
          drawers.setGlobalAssistantOpen(false);
          guardFormatLeave(() => openComparedProduct(id));
        }}
      />
      <div className="main">
        {signOutFailed && <div role="alert" className="error">{t("account.signOutError")}</div>}
        {(workspace.anonymousHosted || workspace.mayBeAnonymous) && view !== "settings" && (
          <header className={`app-topbar${workspace.anonymousHosted ? "" : " app-topbar--reserved"}`}>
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
            onOpenComparedProduct={comparisonApi ? openComparedProduct : undefined}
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
            onSuppliersChanged={() => {
              setSuppliersRefreshVersion((n) => n + 1);
              flow.reconcileActiveSession();
            }}
            onOpenNotesForSupplier={memoryApi ? drawers.openNotesForSupplier : undefined}
          />
        ) : view === "comparison" && comparisonApi ? (
          <ComparisonContainer
            key={`comparison:${workspace.workspaceIdentityKey}`}
            api={comparisonApi}
            dataReady={dataReady}
            onUpload={startNewFile}
            canOpenRow={(cost) => flow.canOpenCitation(rowCitation(cost))}
            onOpenRow={(cost, supplierCode, supplier) => flow.openCitation(rowCitation(cost, supplierCode, supplier))}
            focusProduct={comparedProduct}
            openError={flow.error}
            onRateChoice={setComparisonRate}
            savedElsewhere={comparedInChat}
          />
        ) : view === "settings" ? (
          <AccountSettings
            api={workspace.workspaceOn ? workspace.workspaceApi : null}
            state={!dataReady ? "loading" : workspace.workspaceOn && workspace.workspaceLink === null ? "failed" : "ready"}
            onRetry={workspace.whenWorkspaceReady}
            account={workspace.workspaceAccount}
            onAccountChange={workspace.setWorkspaceAccount}
            link={workspace.workspaceLink}
            onLinkChange={workspace.setWorkspaceLink}
            googleClientId={workspace.googleClientId}
            keepsPreferences={preferencesApi !== null}
            preferencesFailed={preferencesFailed}
            onDeleted={(what) => { rememberSignedIn(false); setDeleted(what); }}
          />
        ) : view === "format" && formatApi ? (
          <FormatView
            onBack={backToReview ? () => navigate("upload") : undefined}
            leaving={pendingLeave && {
              onDiscard: () => { setPendingLeave(null); formatDirtyRef.current = false; pendingLeave(); },
              onStay: () => setPendingLeave(null),
            }}
          >
            {dataReady && <OutputFormatContainer key={workspace.workspaceIdentityKey} api={formatApi} standardColumnsApi={standardColumnsApi} onChange={setSavedFormat} onDirtyChange={trackFormatDirty} />}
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
                  googleTerms={notices.googleTerms}
                  googleTermsDialogRef={googleTermsDialogRef}
                  onAcceptTerms={() => void google.handleGoogleCredential(notices.googleTerms!.credential, "auto", true)}
                  onCancelTerms={() => notices.setGoogleTerms(null)}
                  workspaceLink={workspace.workspaceLink}
                  workspaceAccount={workspace.workspaceAccount}
                  googleClientId={workspace.googleClientId}
                  onGoogleCredential={(credential) => void google.handleGoogleCredential(credential, "auto")}
                />
              ),
            }}
          />
        )}
      </div>
    </div>
  );
}
