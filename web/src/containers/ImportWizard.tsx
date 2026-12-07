import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient, ApiError, AssistantApiClient, CombinedExportApiClient, EventsApiClient, ExportFile, ExportSheet, MemoryApiClient, OutputFormatApiClient, SampleApiClient, SuppliersApiClient, WorkspaceApiClient } from "../shared/api/client";
import { useServerConfig } from "../shared/api/serverConfig";
import type { AssistantCitation, AssistantScreen, ColumnRole, CreateImportInput, PriceReport, FunnelEvent, GoogleResolution, Memory, OutputFormat, PreviewFilter, Question, ResolveRowsInput, ResolveRowsResult, SessionState, WorkspaceAccount } from "../shared/api/types";
import { Button } from "../shared/ui/atoms/Button";
import { TapeLoader } from "../shared/ui/atoms/TapeLoader";
import { CountsSummary } from "../components/molecules/CountsSummary";
import { useCsvDelimiter } from "../shared/lib/csvDelimiter";
import { DownloadList } from "../components/molecules/DownloadList";
import { NoticeList } from "../shared/ui/molecules/NoticeList";
import { type SampleData } from "../components/molecules/SamplePreview";
import { SaveNoteOffer } from "../components/molecules/RememberSuggestion";
import { SignInNudge } from "../components/molecules/SignInNudge";
import { SheetPreview } from "../components/organisms/ApprovePanel";
import { ColumnsTable } from "../components/organisms/ColumnsTable";
import { ErrorBanner } from "../shared/ui/organisms/ErrorBanner";
import { FxPanel } from "../components/organisms/FxPanel";
import { HeaderChoice } from "../components/organisms/HeaderChoice";
import { PreviewTable, type PreviewFocusTarget } from "../components/organisms/PreviewTable";
import { QuestionsPanel } from "../components/organisms/QuestionsPanel";
import { ReuseBanner } from "../components/organisms/ReuseBanner";
import { RemitoSummary, type Assumption, type Comparison } from "../components/organisms/RemitoSummary";
import { RejectedList } from "../components/organisms/RejectedList";
import { SideDrawer } from "../shared/ui/organisms/SideDrawer";
import { HomeContainer } from "./HomeContainer";
import { Sidebar, type ShellView } from "../shared/ui/organisms/Sidebar";
import { Stepper, type StepId, type StepItem } from "../shared/ui/organisms/Stepper";
import { WorkspacePanel } from "../components/organisms/WorkspacePanel";
import { NotAPriceListNotice } from "../components/molecules/NotAPriceListNotice";
import { UploadForm } from "../components/organisms/UploadForm";
import type { QueueDraft } from "../components/organisms/UploadForm";
import { UploadQueueTray, QueueSummary, type QueueItem } from "../components/organisms/UploadQueueTray";
import { captureGroup, storedGroup } from "../shared/lib/group";
import { clearHandoffParam, handoffExpected, saveHandoff, takeHandoff, type Handoff } from "../lib/handoff";
import { dismissExportSignInNudge, isExportSignInNudgeDismissed } from "../lib/signInNudge";
import { formatDate } from "../lib/home";
import { formatDecimalText, formatFigure, formatInteger } from "../shared/lib/decimalText";
import { describeError, formatTypedValue } from "../shared/i18n/serverText";
import { useI18n, type TextKey } from "../shared/i18n";
import { PriceChanges } from "./PriceChanges";
import { AssistantContainer } from "./AssistantContainer";
import { MemoryPanelContainer } from "./MemoryPanelContainer";
import { OutputFormatContainer } from "./OutputFormatContainer";
import { toApiError, usePreview } from "./usePreview";

// Steps that change the plan; the server refuses them once the import is approved.
const PLAN_STEPS: StepId[] = ["header", "columns", "questions"];

const TITLES: Record<StepId, { title: TextKey; lede: TextKey }> = {
  upload: { title: "title.upload", lede: "lede.upload" },
  header: { title: "title.header", lede: "lede.header" },
  columns: { title: "title.columns", lede: "lede.columns" },
  questions: { title: "title.questions", lede: "lede.questions" },
  preview: { title: "title.preview", lede: "lede.preview" },
  format: { title: "title.format", lede: "lede.format" },
  approve: { title: "title.approve", lede: "lede.approve" },
};

/** Where a fresh import starts: the technical steps only when something in them needs the user. */
function firstStep(session: SessionState): StepId {
  if (session.mode === "reuse" && session.changes.length > 0) return "columns";
  return stepAfterColumns(session);
}

function stepAfterColumns(session: SessionState): StepId {
  if (session.status === "role_confirmation_required") return "columns";
  return session.status === "questions_pending" || session.status === "fx_rate_required" ? "questions" : "preview";
}

// React renders a mounting component twice in development; the second pass must still see the token.
let pendingLinkToken: string | null = null;

function takeLinkToken(): string | null {
  if (typeof window === "undefined") return null;
  const match = /^#w=([A-Za-z0-9_-]{43})$/.exec(window.location.hash);
  if (match) {
    pendingLinkToken = match[1];
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
  return pendingLinkToken;
}

/** How long starting an import may take before the generic wait line gives way to the note that the model is getting ready. */
const SLOW_START_MS = 5000;
const PRODUCTS_DOWNLOAD = /\/imports\/[^/?#]+\/export(?:[?#]|$)/;

/** Owns the import session and the calls to the API; the steps themselves are presentational. */
export function ImportWizard({ api }: { api: ApiClient }) {
  const { t, language } = useI18n();
  const { hosted, config, loaded } = useServerConfig();
  // The group a tester's link names; events are fire-and-forget and never reach the user.
  const [group] = useState(captureGroup);
  const eventsApi = typeof (api as Partial<EventsApiClient>).recordEvent === "function" ? (api as ApiClient & EventsApiClient) : null;
  const track = useCallback((event: FunnelEvent) => {
    if (!eventsApi) return;
    try {
      eventsApi.recordEvent(event, group ?? storedGroup()).catch(() => undefined);
    } catch {
      // Never let the record get in the way of the flow.
    }
  }, [eventsApi, group]);
  const visitSent = useRef(false);
  useEffect(() => {
    if (visitSent.current) return;
    visitSent.current = true;
    track("visit");
  }, [track]);
  // In workspace mode the cookie from GET /workspace must exist before any other data call.
  const workspaceApi = typeof (api as Partial<WorkspaceApiClient>).workspace === "function" ? (api as ApiClient & WorkspaceApiClient) : null;
  const workspaceOn = config?.workspaces === true;
  const [workspaceLink, setWorkspaceLink] = useState<string | null>(null);
  const workspaceLinkRef = useRef<string | null>(null);
  workspaceLinkRef.current = workspaceLink;
  const [workspaceAccount, setWorkspaceAccount] = useState<WorkspaceAccount | null>(null);
  const [workspaceSettled, setWorkspaceSettled] = useState(false);
  const [workspaceEpoch, setWorkspaceEpoch] = useState(0);
  const workspaceRequested = useRef(false);
  // The token of a personal link (`/app#w=<token>`), read once and removed from the URL at once.
  const [linkToken] = useState(takeLinkToken);
  useEffect(() => { pendingLinkToken = null; }, []);
  const [switchPrompt, setSwitchPrompt] = useState(false);
  const [googleConflict, setGoogleConflict] = useState<{ credential: string; email: string } | null>(null);
  const googleConflictRef = useRef(googleConflict);
  const updateGoogleConflict = useCallback((next: { credential: string; email: string } | null) => {
    googleConflictRef.current = next;
    setGoogleConflict(next);
  }, []);
  const [googlePasswordEmail, setGooglePasswordEmail] = useState<string | null>(null);
  const [googleError, setGoogleError] = useState(false);
  const [resetPrompt, setResetPrompt] = useState(false);
  const stageTitleRef = useRef<HTMLHeadingElement>(null);
  const resetDialogRef = useRef<HTMLDivElement>(null);
  const switchDialogRef = useRef<HTMLDivElement>(null);
  const googleConflictDialogRef = useRef<HTMLDivElement>(null);
  const didMountRef = useRef(false);
  const continueWithWorkspace = useCallback(() => {
    if (!workspaceApi) {
      setWorkspaceSettled(true);
      return;
    }
    workspaceApi.workspace()
      .then((result) => {
        setWorkspaceLink(result.link);
        setWorkspaceAccount(result.account ?? null);
      })
      .catch(() => {})
      .finally(() => setWorkspaceSettled(true));
  }, [workspaceApi]);
  const claimThenContinue = useCallback(async () => {
    const token = linkToken;
    if (token && workspaceApi) {
      try {
        const claimed = await workspaceApi.claimWorkspace(token);
        citationJumpRef.current += 1;
        setWorkspaceLink(claimed.link);
        setWorkspaceAccount(claimed.account ?? null);
      } catch {
        // A refused link leaves the cookie untouched; the normal flow below still gives a workspace.
      }
    }
    continueWithWorkspace();
  }, [workspaceApi, continueWithWorkspace, linkToken]);
  useEffect(() => {
    if (!workspaceOn || workspaceRequested.current) return;
    workspaceRequested.current = true;
    const token = linkToken;
    if (!token || !workspaceApi) {
      continueWithWorkspace();
      return;
    }
    workspaceApi.currentWorkspace()
      .then((current) => {
        if (current === null || current.link.endsWith(`#w=${token}`)) return claimThenContinue();
        setSwitchPrompt(true);
      })
      .catch(() => claimThenContinue());
  }, [workspaceOn, workspaceApi, linkToken, continueWithWorkspace, claimThenContinue]);
  const dataReady = loaded && (!workspaceOn || workspaceSettled);
  const anonymousHosted = workspaceOn && dataReady && workspaceLink !== null && workspaceAccount === null;
  const anonymousHostedRef = useRef(anonymousHosted);
  anonymousHostedRef.current = anonymousHosted;
  const [exportNudgeVisible, setExportNudgeVisible] = useState(false);
  const exportNudgeConsumedRef = useRef(false);
  const exportNudgeScopeRef = useRef(0);
  const hideExportNudge = () => {
    exportNudgeScopeRef.current += 1;
    setExportNudgeVisible(false);
  };
  const triggerExportNudge = (expectedScope?: number) => {
    if (expectedScope !== undefined && exportNudgeScopeRef.current !== expectedScope) return;
    if (!anonymousHostedRef.current || exportNudgeConsumedRef.current || isExportSignInNudgeDismissed()) return;
    exportNudgeConsumedRef.current = true;
    dismissExportSignInNudge();
    setExportNudgeVisible(true);
  };
  const dismissExportNudge = () => {
    exportNudgeConsumedRef.current = true;
    dismissExportSignInNudge();
    setExportNudgeVisible(false);
  };
  const [session, setSession] = useState<SessionState | null>(null);
  const [step, setStep] = useState<StepId>("upload");
  const stepRef = useRef<StepId>(step);
  stepRef.current = step;
  const [headerNeeded, setHeaderNeeded] = useState(false);
  // The columns step is hidden unless it needs the user; once shown it stays in the route back.
  const [columnsOpened, setColumnsOpened] = useState(false);
  useEffect(() => {
    if (step === "columns") setColumnsOpened(true);
  }, [step]);
  // True once the server has stored an answer given in this import.
  const [answerSaved, setAnswerSaved] = useState(false);
  const [expectsHandoff] = useState(handoffExpected);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);
  const busyCountRef = useRef(0);
  const creatingImportRef = useRef(false);
  const [busy, setBusy] = useState(false);
  // True while an import is being created; after a few seconds the wait gets an honest note (cold model start).
  const [starting, setStarting] = useState(false);
  const [slowStart, setSlowStart] = useState(false);
  useEffect(() => {
    if (!starting) return;
    const timer = setTimeout(() => setSlowStart(true), SLOW_START_MS);
    return () => {
      clearTimeout(timer);
      setSlowStart(false);
    };
  }, [starting]);
  const [error, setError] = useState<ApiError | null>(null);
  // The server only lists open questions; answered ones are remembered here so they stay changeable.
  const [askedQuestions, setAskedQuestions] = useState<Question[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [formatOpen, setFormatOpen] = useState(false);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [globalAssistantOpen, setGlobalAssistantOpen] = useState(false);
  const [pendingCitationFilter, setPendingCitationFilter] = useState<{
    sessionId: string;
    filter: PreviewFilter;
    rowNumber: number | null;
  } | null>(null);
  const [focusPreviewTarget, setFocusPreviewTarget] = useState<PreviewFocusTarget | null>(null);
  const citationJumpRef = useRef(0);
  const [highlightedMemoryId, setHighlightedMemoryId] = useState<string | null>(null);
  const [savedFormat, setSavedFormat] = useState<OutputFormat | null>(null);
  const [savedSuppliers, setSavedSuppliers] = useState<string[]>([]);
  const [approveTab, setApproveTab] = useState<"files" | "report">("files");
  // The remito is the face of stage 3; the row table or comparison report opens only on request.
  const [rowsOpen, setRowsOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  // The question the remito's "Cambiar" sends the user back to.
  const [reopenId, setReopenId] = useState<string | null>(null);
  const [reportState, setReportState] = useState<Comparison | null>(null);
  const assistantApi = typeof (api as Partial<AssistantApiClient>).askAssistant === "function" ? (api as ApiClient & AssistantApiClient) : null;
  const memoryApi = "listMemories" in api ? (api as ApiClient & MemoryApiClient) : null;
  const sampleApi = typeof (api as Partial<SampleApiClient>).listSamples === "function" ? (api as ApiClient & SampleApiClient) : null;
  const suppliersApi = typeof (api as Partial<SuppliersApiClient>).listSuppliers === "function" ? (api as ApiClient & SuppliersApiClient) : null;
  const formatApi = "getOutputFormat" in api ? (api as ApiClient & OutputFormatApiClient) : null;

  useEffect(() => {
    if (!formatApi || !dataReady) return;
    let active = true;
    formatApi.getOutputFormat()
      .then((stored) => { if (active) setSavedFormat(stored); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [formatApi, dataReady]);

  // Optimistic answers & serialized request queue
  const [localAnswers, setLocalAnswers] = useState<Record<string, string>>({});
  const answerQueueRef = useRef<Promise<void>>(Promise.resolve());
  const pendingAnswersRef = useRef<Record<string, string>>({});
  const [answeringCount, setAnsweringCount] = useState(0);
  // Bumped for every new import, so a late reply about the previous one is ignored.
  const generationRef = useRef(0);
  const sessionRef = useRef<SessionState | null>(null);
  const [sample, setSample] = useState<SampleData | null>(null);
  const [sheets, setSheets] = useState<Partial<Record<ExportFile, ExportSheet>>>({});
  // A rate changed on the preview step reloads it; say so, since the figures move under the user.
  const [rateChanged, setRateChanged] = useState(false);
  const [resolutionRevision, setResolutionRevision] = useState(0);
  const [resolutionNotice, setResolutionNotice] = useState<string | null>(null);
  const [restoringIgnored, setRestoringIgnored] = useState(false);
  useEffect(() => {
    setRateChanged(false);
    setResolutionNotice(null);
    if (step !== "preview") {
      setRowsOpen(false);
      setReportOpen(false);
    }
    if (step !== "questions") {
      setReopenId(null);
      setAssistantOpen(false);
    }
  }, [step]);
  const approvedId = session?.approved ? session.id : null;

  // What stage 3 shows: the remito before signing, the signed remito after, and the rows/report when asked for.
  const stageThree = step === "preview" || step === "approve";
  const reviewing = session !== null && stageThree && !session.approved;
  const showRemito = reviewing && !(step === "preview" && (rowsOpen || reportOpen));
  const showSigned = session !== null && session.approved && step === "approve";
  const showDetail = session !== null && step === "preview" && (rowsOpen || session.approved);
  const showPreviewReport = reviewing && step === "preview" && reportOpen;
  const reportSessionId =
    session !== null && stageThree && (session.approved || session.status === "ready_for_preview")
      ? session.id
      : null;

  useEffect(() => {
    if (!suppliersApi || !dataReady) return;
    let active = true;
    suppliersApi.listSuppliers()
      .then((names) => { if (active) setSavedSuppliers(names); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [suppliersApi, dataReady, workspaceLink, approvedId]);

  // The file preview reads the exported file itself, so it can only exist once the user signed.
  useEffect(() => {
    setSheets({});
    if (!approvedId) return;
    let active = true;
    for (const file of ["products", "rejected"] as const) {
      api.exportSheet(approvedId, file)
        .then((loaded) => { if (active) setSheets((current) => ({ ...current, [file]: loaded })); })
        // The downloads stay available; a preview is a convenience and is simply left out.
        .catch(() => undefined);
    }
    return () => { active = false; };
  }, [api, approvedId]);

  useEffect(() => {
    if (session?.id) {
      api.getSample(session.id, 5)
        .then(setSample)
        .catch(() => setSample(null));
    } else {
      setSample(null);
    }
  }, [session?.id, session?.header?.row_index]);

  const effectiveAnswers = useMemo(
    () => ({ ...(session?.answers ?? {}), ...localAnswers }),
    [session?.answers, localAnswers],
  );

  const remember = (next: SessionState) => {
    sessionRef.current = next;
    setSession(next);
    setAskedQuestions((known) => {
      const fresh = next.questions.filter((item) => !known.some((old) => old.id === item.id));
      const updated = known.map((old) => next.questions.find((item) => item.id === old.id) ?? old);
      return [...updated, ...fresh];
    });
  };
  const visibleQuestions = session
    ? askedQuestions.filter(
        (item) => session.questions.some((open) => open.id === item.id) || item.id in effectiveAnswers,
      )
    : [];

  const previewEnabled =
    session !== null &&
    (step === "preview" || step === "format" || step === "approve" || (step === "questions" && session.status === "ready_for_preview"));
  // Everything the server uses to compute the preview; when it changes, the preview is stale.
  const planRevision = session
    ? JSON.stringify([session.header.row_index, session.columns.map((item) => item.role), session.answers, session.fx?.snapshot, resolutionRevision])
    : "";
  const preview = usePreview(api, session?.id ?? null, previewEnabled, planRevision);

  // The comparison with the supplier's previous approved list is available both before signing (ready_for_preview) and after approval.
  useEffect(() => {
    setReportState(null);
    if (!reportSessionId) return;
    let active = true;
    (async () => api.report(reportSessionId))()
      .then((report) => {
        if (active) setReportState(report?.summary ? { kind: "report", report: report as PriceReport } : { kind: "unknown" });
      })
      .catch((failure) => {
        if (!active) return;
        const error = toApiError(failure);
        setReportState(error.code === "no_previous_import" || error.status === 404 ? { kind: "first" } : { kind: "unknown" });
      });
    return () => { active = false; };
  }, [api, reportSessionId, session?.approved, planRevision]);

  const loadRowContext = useCallback(
    (rowNumber: number) => api.getRowContext!(session!.id, rowNumber, 2),
    [api, session?.id],
  );

  const handleResolveRows = async (input: ResolveRowsInput): Promise<ResolveRowsResult> => {
    if (!session || !api.resolveRows) {
      throw new Error("Row resolution is not available");
    }
    const result = await api.resolveRows(session.id, input);
    const countText = formatInteger(result.affected, language);
    if (input.action === "restore_ignored") {
      setResolutionNotice(t(result.affected === 1 ? "preview.resolve.restored.one" : "preview.resolve.restored.other", { count: countText }));
    } else if (input.action === "ignore_row" || input.action === "ignore_by_reason") {
      setResolutionNotice(t(result.affected === 1 ? "preview.resolve.ignored.one" : "preview.resolve.ignored.other", { count: countText }));
    } else {
      setResolutionNotice(t(result.affected === 1 ? "preview.resolve.done.one" : "preview.resolve.done.other", { count: countText }));
    }
    if (preview.filter.status === "rejected" && result.totals.rejected === 0) {
      preview.setFilter({ ...preview.filter, status: "all" });
    } else {
      setResolutionRevision((value) => value + 1);
    }
    return result;
  };

  const handleRestoreIgnored = async () => {
    if (!api.resolveRows || restoringIgnored) return;
    setRestoringIgnored(true);
    setError(null);
    try {
      await handleResolveRows({ action: "restore_ignored" });
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setRestoringIgnored(false);
    }
  };

  const finalCosts = preview.page?.items
    ? preview.page.items
        .slice(0, 5)
        .map((item) =>
          item.record?.unit_cost_net ? formatFigure(`${item.record.unit_cost_net} ${item.record.currency ?? ""}`.trim(), language) : null,
        )
    : undefined;

  async function run(action: () => Promise<void>): Promise<boolean> {
    busyCountRef.current += 1;
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (failure) {
      setError(toApiError(failure));
      return false;
    } finally {
      busyCountRef.current = Math.max(0, busyCountRef.current - 1);
      if (busyCountRef.current === 0) setBusy(false);
    }
  }

  /** Drop answers not yet confirmed; the server's answers are the truth from now on. */
  function forgetLocalAnswers() {
    setLocalAnswers({});
    pendingAnswersRef.current = {};
  }

  /** Start over: no answer still in flight may touch the next import. */
  function resetAnswerQueue() {
    generationRef.current += 1;
    answerQueueRef.current = Promise.resolve();
    setAnsweringCount(0);
    forgetLocalAnswers();
  }

  /** Take a freshly created import as the one under review. */
  const open = (created: SessionState) => {
    citationJumpRef.current += 1;
    hideExportNudge();
    setAskedQuestions([]);
    setColumnsOpened(false);
    setAnswerSaved(false);
    setApproveTab("files");
    setRowsOpen(false);
    setReportOpen(false);
    setFocusPreviewTarget(null);
    setPendingCitationFilter(null);
    setResolutionNotice(null);
    setResolutionRevision(0);
    remember(created);
    track("import_started");
    const needsHeader = created.status === "header_choice_required";
    setHeaderNeeded(needsHeader);
    setStep(needsHeader ? "header" : firstStep(created));
  };

  // The last single-file attempt, kept so "it is a price list, continue anyway" can resend exactly the same options.
  const lastInputRef = useRef<CreateImportInput | null>(null);
  const upload = (input: CreateImportInput) => {
    if (creatingImportRef.current) return Promise.resolve(false);
    creatingImportRef.current = true;
    lastInputRef.current = input;
    // A failed hand-off keeps its retry action only for the continuation of the same rejected
    // input; any other upload is a different input and drops it.
    if (!input.continueAnyway) setFailedHandoff(null);
    return run(async () => {
      resetAnswerQueue();
      setStarting(true);
      try {
        open(await api.createImport(input));
        setFailedHandoff(null);
      } finally {
        setStarting(false);
        creatingImportRef.current = false;
      }
    });
  };

  // A file or sample chosen on the landing page: taken once when entered via `/app?handoff`, then imported.
  const [handoffReading, setHandoffReading] = useState<{ fileName: string; supplierName: string } | null>(null);
  const [failedHandoff, setFailedHandoff] = useState<Handoff | null>(null);
  const deferredHandoffRef = useRef<Handoff | null>(null);
  const handoffTried = useRef(false);
  const startHandoffRef = useRef<(handoff: Handoff) => Promise<void>>(async () => undefined);
  startHandoffRef.current = async (handoff) => {
    if (creatingImportRef.current || sessionRef.current !== null) {
      void saveHandoff(handoff).catch(() => undefined);
      return;
    }
    creatingImportRef.current = true;
    clearHandoffParam();
    setFailedHandoff(null);
    resetQueue();
    setView("upload");
    // The reading state shows in the dropzone from the first moment, sample download included.
    setHandoffReading({ fileName: handoff.file?.name ?? "", supplierName: handoff.supplierName });
    let resolvedFile = handoff.file;
    try {
      const ok = await run(async () => {
        if (!resolvedFile) {
          const sampleId = handoff.sampleId;
          if (!sampleApi || !sampleId) throw new Error(`Unknown sample ${sampleId ?? ""}`);
          const listing = (await sampleApi.listSamples()).find((item) => item.id === sampleId);
          if (!listing) throw new Error(`Unknown sample ${sampleId}`);
          setHandoffReading({ fileName: listing.title[language] || listing.file_name, supplierName: handoff.supplierName });
          resolvedFile = await sampleApi.downloadSample(listing);
        }
        resetAnswerQueue();
        setStarting(true);
        try {
          const input: CreateImportInput = { file: resolvedFile, supplierName: handoff.supplierName, language, ...(handoff.note && { note: handoff.note }) };
          lastInputRef.current = input;
          open(await api.createImport(input));
        } finally {
          setStarting(false);
        }
      });
      if (!ok) {
        setFailedHandoff(resolvedFile ? { ...handoff, file: resolvedFile } : handoff);
      }
    } finally {
      creatingImportRef.current = false;
      setHandoffReading(null);
    }
  };
  useEffect(() => {
    if (!expectsHandoff || !dataReady || handoffTried.current) return;
    handoffTried.current = true;
    void takeHandoff().then((handoff) => {
      if (!handoff) {
        clearHandoffParam();
        return;
      }
      // Never start a second import over one the user already submitted or is reviewing.
      // Keep `?handoff` intact when restoring so a reload can still recover if the manual import fails.
      if (!mountedRef.current || creatingImportRef.current || sessionRef.current !== null) {
        void saveHandoff(handoff).catch(() => undefined);
        return;
      }
      // Another non-import operation (such as Google sign-in) is in flight: resume once it settles.
      if (busyCountRef.current > 0 || googleConflictRef.current !== null) {
        deferredHandoffRef.current = handoff;
        return;
      }
      return startHandoffRef.current(handoff);
    });
  }, [expectsHandoff, dataReady]);

  useEffect(() => {
    if (busy || googleConflict !== null || !deferredHandoffRef.current) return;
    const pending = deferredHandoffRef.current;
    deferredHandoffRef.current = null;
    if (creatingImportRef.current || sessionRef.current !== null) {
      void saveHandoff(pending).catch(() => undefined);
      return;
    }
    void startHandoffRef.current(pending);
  }, [busy, googleConflict]);

  // Several files: each one stays its own import; the queue only lives here in the client.
  const [csvDelimiter] = useCsvDelimiter();
  const combinedApi = typeof (api as Partial<CombinedExportApiClient>).downloadCombined === "function" ? (api as ApiClient & CombinedExportApiClient) : null;
  const [queue, setQueue] = useState<QueueItem[] | null>(null);
  const [queueIndex, setQueueIndex] = useState(0);
  const [queueDone, setQueueDone] = useState(false);
  const hasActiveQueue = queue !== null && !queueDone;
  const hasActiveQueueRef = useRef(hasActiveQueue);
  hasActiveQueueRef.current = hasActiveQueue;

  /** Import the first pending file from `from` on; a file that cannot be read is marked failed and the next one is tried. */
  const importFrom = (items: QueueItem[], from: number) => {
    if (creatingImportRef.current) return Promise.resolve(false);
    creatingImportRef.current = true;
    setFailedHandoff(null);
    return run(async () => {
      try {
        let list = items;
        for (let index = from; index < list.length; index += 1) {
          if (list[index].status !== "pending") continue;
          list = list.map((item, position) => (position === index ? { ...item, status: "reviewing" } : item));
          setQueue(list);
          setQueueIndex(index);
          resetAnswerQueue();
          // Starting over bumps the generation: an answer that arrives after that belongs to a discarded queue.
          const generation = generationRef.current;
          setStarting(true);
          try {
            const created = await api.createImport({
              file: list[index].file,
              supplierName: list[index].supplierName,
              sheet: list[index].sheet,
              language: list[index].language ?? language,
              ...(list[index].forceFirstImport && { forceFirstImport: true }),
              ...(list[index].continueAnyway && { continueAnyway: true }),
            });
            if (generation === generationRef.current) open(created);
            return;
          } catch (failure) {
            if (generation !== generationRef.current) return;
            const reason = failure && typeof (failure as ApiError).code === "string" ? describeError(failure as ApiError, language) : failure instanceof Error ? failure.message : String(failure);
            const rejection = (failure as ApiError | null)?.code === "not_a_price_list" ? ((failure as ApiError).details ?? {}) : null;
            list = list.map((item, position) => (position === index ? { ...item, status: "failed", error: reason, rejection } : item));
          } finally {
            setStarting(false);
          }
        }
        setQueue(list);
        sessionRef.current = null;
        setSession(null);
        setHeaderNeeded(false);
        setSample(null);
        hideExportNudge();
        setQueueDone(true);
      } finally {
        creatingImportRef.current = false;
      }
    });
  };

  const startQueue = (drafts: QueueDraft[]) =>
    void importFrom(drafts.map((draft) => ({ ...draft, sessionId: null, accepted: 0, status: "pending", error: null })), 0);

  /** "It is a price list": resend only that failed file, with its own options, once no other file is under review. */
  const continueQueueFileAnyway = (index: number) => {
    if (!queue || queue[index]?.status !== "failed") return;
    setQueueDone(false);
    void importFrom(queue.map((item, position) => (position === index ? { ...item, status: "pending", error: null, rejection: null, continueAnyway: true } : item)), index);
  };

  const markCurrent = (change: Partial<QueueItem>) =>
    setQueue((items) => items && items.map((item, position) => (position === queueIndex ? { ...item, ...change } : item)));
  const skipCurrent = () => {
    if (!queue) return;
    void importFrom(queue.map((item, position) => (position === queueIndex ? { ...item, status: "skipped" } : item)), queueIndex + 1);
  };

  const downloadCombined = (format: "csv" | "xlsx", kind: ExportFile) =>
    run(async () => {
      if (!combinedApi || !queue) return;
      const nudgeScope = exportNudgeScopeRef.current;
      const ids = queue.filter((item) => item.status === "approved" && item.sessionId).map((item) => item.sessionId as string);
      const { blob, fileName } = await (format === "csv" && csvDelimiter === "semicolon"
        ? combinedApi.downloadCombined(ids, format, kind, csvDelimiter)
        : combinedApi.downloadCombined(ids, format, kind));
      if (kind === "products") {
        track("downloaded");
        triggerExportNudge(nudgeScope);
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = fileName;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    });

  function resetQueue() {
    setQueue(null);
    setQueueIndex(0);
    setQueueDone(false);
  }

  const chooseHeader = (rowIndex: number | null) =>
    run(async () => {
      if (!session) return;
      const next = await api.chooseHeader(session.id, rowIndex);
      remember(next);
      // The server clears every answer when the header changes.
      forgetLocalAnswers();
      setStep(firstStep(next));
    });

  const confirmColumns = (edits: Record<number, ColumnRole>) =>
    run(async () => {
      if (!session) return;
      const next = Object.keys(edits).length > 0 ? await api.setRoles(session.id, edits) : session;
      remember(next);
      if (next !== session) forgetLocalAnswers();
      setStep(stepAfterColumns(next));
    });

  const answer = (questionId: string, option: string) => {
    if (!session) return;
    const sessionId = session.id;
    const generation = generationRef.current;
    // Show the selection immediately
    setLocalAnswers((prev) => ({ ...prev, [questionId]: option }));
    pendingAnswersRef.current[questionId] = option;
    setAnsweringCount((count) => count + 1);

    // Chain onto the queue to send answers to the server in order
    answerQueueRef.current = answerQueueRef.current
      .then(async () => {
        if (generation !== generationRef.current) return; // a new import started meanwhile
        try {
          const next = await api.answer(sessionId, questionId, option);
          if (generation !== generationRef.current) return;
          if (pendingAnswersRef.current[questionId] === option) {
            delete pendingAnswersRef.current[questionId];
          }
          remember(next);
          setAnswerSaved(true);
          setLocalAnswers(() => ({ ...next.answers, ...pendingAnswersRef.current }));
          if (
            Object.keys(pendingAnswersRef.current).length === 0 &&
            next.status === "ready_for_preview" &&
            stepRef.current === "questions"
          ) {
            setStep("preview");
          }
        } catch (failure) {
          if (generation !== generationRef.current) return;
          // A refused answer must not stay on screen as chosen; fall back to the server's answer.
          if (pendingAnswersRef.current[questionId] === option) {
            delete pendingAnswersRef.current[questionId];
            setLocalAnswers(({ [questionId]: _refused, ...rest }) => rest);
          }
          setError(toApiError(failure));
        } finally {
          if (generation === generationRef.current) setAnsweringCount((count) => Math.max(0, count - 1));
        }
      });
  };

  const changeRate = (call: (sessionId: string) => Promise<SessionState>) =>
    run(async () => {
      if (!session) return;
      const next = await call(session.id);
      remember(next);
      if (stepRef.current === "questions" && next.status === "ready_for_preview") {
        setStep("preview");
      } else if (stepRef.current === "preview" && JSON.stringify(next.fx?.snapshot) !== JSON.stringify(session.fx?.snapshot)) {
        setRateChanged(true);
      }
    });
  const setManualRate = (rate: string) => changeRate((sessionId) => api.setManualRate(sessionId, rate));
  const refreshRate = () => changeRate((sessionId) => api.refreshRate(sessionId));

  const approve = () =>
    run(async () => {
      if (!session) return;
      const approved = await api.approve(session.id);
      track("approved");
      sessionRef.current = approved;
      setSession(approved);
      markCurrent({ status: "approved", sessionId: approved.id, accepted: preview.page?.totals.accepted ?? 0 });
      setStep("approve");
    });

  /** Saves the note given with this file as a supplier note; the message is the error to show, or null. */
  async function saveNote(): Promise<string | null> {
    const note = session?.note?.trim();
    if (!session || !memoryApi || !note) return null;
    try {
      const created = await memoryApi.createMemoryNote(note, session.supplier_name);
      setMemories((known) => known.some((item) => item.id === created.id) ? known : [...known, created]);
      return null;
    } catch (failure) {
      return failure instanceof Error ? failure.message : String(failure);
    }
  }

  async function rememberSuggestion(questionId: string): Promise<string | null> {
    if (!session || !memoryApi) return null;
    try {
      const created = await memoryApi.rememberSuggestion(session.id, questionId);
      setMemories((known) => known.some((item) => item.id === created.id) ? known : [...known, created]);
      return null;
    } catch (failure) {
      return failure instanceof Error ? failure.message : String(failure);
    }
  }

  function performResetToUpload() {
    citationJumpRef.current += 1;
    hideExportNudge();
    setResetPrompt(false);
    setError(null);
    setFailedHandoff(null);
    setGoogleError(false);
    setGooglePasswordEmail(null);
    setResolutionNotice(null);
    setResolutionRevision(0);
    setRowsOpen(false);
    setReportOpen(false);
    setFocusPreviewTarget(null);
    setPendingCitationFilter(null);
    resetQueue();
    setSession(null);
    sessionRef.current = null;
    setHeaderNeeded(false);
    setColumnsOpened(false);
    setAnswerSaved(false);
    resetAnswerQueue();
    setSample(null);
    setStep("upload");
  }

  async function handleGoogleCredential(credential: string, resolution: GoogleResolution = "auto") {
    if (!workspaceApi?.googleSignIn) return;
    busyCountRef.current += 1;
    setBusy(true);
    setError(null);
    setGoogleError(false);
    setGooglePasswordEmail(null);
    try {
      const reply = await workspaceApi.googleSignIn(credential, resolution);
      if (reply.status === "password_required") {
        updateGoogleConflict(null);
        setGooglePasswordEmail(reply.account?.email ?? "");
        return;
      }
      if (reply.status === "conflict") {
        updateGoogleConflict({ credential, email: reply.account?.email ?? "" });
        return;
      }
      updateGoogleConflict(null);
      const workspaceChanged = Boolean(reply.link && reply.link !== workspaceLinkRef.current);
      if (workspaceChanged) {
        citationJumpRef.current += 1;
        setGlobalAssistantOpen(false);
      }
      if (reply.link) setWorkspaceLink(reply.link);
      setWorkspaceAccount(reply.account ?? null);
      if (reply.status === "switched") {
        setGlobalAssistantOpen(false);
        setWorkspaceEpoch((value) => value + 1);
        performResetToUpload();
        formatApi?.getOutputFormat().then(setSavedFormat).catch(() => undefined);
      }
    } catch {
      setGoogleError(true);
    } finally {
      busyCountRef.current = Math.max(0, busyCountRef.current - 1);
      if (busyCountRef.current === 0) setBusy(false);
    }
  }

  async function handleUnlinkGoogle() {
    if (!workspaceApi?.unlinkGoogleAccount) return;
    setGoogleError(false);
    await run(async () => {
      const res = await workspaceApi.unlinkGoogleAccount!();
      citationJumpRef.current += 1;
      setWorkspaceLink(res.link);
      setWorkspaceAccount(res.account ?? null);
    });
  }

  // Home needs the activity endpoint; without it the app is the upload flow, as before.
  const [view, setView] = useState<ShellView>(() => (api.activity && !expectsHandoff ? "home" : "upload"));
  function navigate(target: ShellView) {
    citationJumpRef.current += 1;
    if (target === "home" && api.activity) {
      hideExportNudge();
      setError(null);
      setFailedHandoff(null);
      setResetPrompt(false);
      setAssistantOpen(false);
      setView("home");
      return;
    }
    setView("upload");
    select("upload");
  }

  function select(id: StepId) {
    citationJumpRef.current += 1;
    setError(null);
    if (id === "upload") {
      const hasUnsavedWork = (session !== null && !session.approved) || (queue !== null && !queueDone);
      if (hasUnsavedWork) {
        setResetPrompt(true);
        return;
      }
      performResetToUpload();
      return;
    }
    setResetPrompt(false);
    setStep(id);
  }

  useEffect(() => {
    if (!didMountRef.current) {
      didMountRef.current = true;
      return;
    }
    stageTitleRef.current?.focus();
  }, [step, queueDone, rowsOpen, reportOpen]);

  useEffect(() => {
    if (resetPrompt) resetDialogRef.current?.focus();
  }, [resetPrompt]);

  useEffect(() => {
    if (switchPrompt) switchDialogRef.current?.focus();
  }, [switchPrompt]);

  useEffect(() => {
    if (googleConflict) googleConflictDialogRef.current?.focus();
  }, [googleConflict]);

  const order: StepId[] = [
    "upload",
    ...(headerNeeded ? (["header"] as const) : []),
    ...(columnsOpened || step === "columns" ? (["columns"] as const) : []),
    "questions",
    "preview",
    "approve",
  ];
  const current = order.indexOf(step);
  const steps: StepItem[] = order.map((id, position) => ({
    id,
    state: position < current ? "done" : position === current ? "current" : "upcoming",
    locked: session?.approved === true && PLAN_STEPS.includes(id),
  }));
  const previousStep = !queueDone
    ? steps.slice(0, current).reverse().find((item) => !item.locked) ?? null
    : null;

  const confirmedFormat = savedFormat?.state === "confirmed" ? savedFormat : null;
  const formatCount = confirmedFormat?.columns.length ?? 0;
  const sidebarFormatHint = confirmedFormat
    ? t(formatCount === 1 ? "nav.formatCustom.one" : "nav.formatCustom", { n: formatCount })
    : t("nav.formatStandard");
  const approveFormatSummary = confirmedFormat
    ? t(formatCount === 1 ? "format.approveBarCustom.one" : "format.approveBarCustom", { n: formatCount })
    : t("format.approveBarStandard");

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.key !== "Enter") return;
      const target = event.target as HTMLElement | null;
      if (
        target?.tagName === "TEXTAREA" ||
        globalAssistantOpen ||
        target?.closest?.(".assistant-panel, .assistant-drawer")
      ) {
        return;
      }
      if (showDetail && session && !session.approved && !busy) {
        event.preventDefault();
        setRowsOpen(false);
      } else if (showPreviewReport && session && !session.approved && !busy) {
        event.preventDefault();
        setReportOpen(false);
      } else if (showRemito && preview.page && !busy) {
        event.preventDefault();
        void approve();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  // One line per answer that shapes a cost, as the session exposes them; never a guess.
  const assumptions: Assumption[] = session
    ? [
        ...visibleQuestions
          .filter((item) => item.id in effectiveAnswers)
          .map((item) => {
            const token = effectiveAnswers[item.id];
            const option = item.options.find((candidate) => candidate.token === token);
            return {
              id: item.id,
              item: option ? option.label[language] : t("question.custom.chosen", { value: formatTypedValue(item.id, token, language) }),
              question: item.text[language],
            };
          }),
        ...(session.fx?.snapshot
          ? [{
              id: "fx",
              item: t("remito.rate", { rate: t("fx.rateLine", { from: session.fx.from, to: session.fx.to, rate: formatDecimalText(session.fx.snapshot.rate, language) }) }),
            }]
          : []),
      ]
    : [];
  const changeAssumption = (assumption: Assumption) => {
    setReopenId(assumption.id === "fx" ? null : assumption.id);
    select("questions");
  };
  const comparison: Comparison = reportSessionId ? reportState ?? { kind: "loading" } : { kind: "unknown" };
  const openRows = () => {
    setStep("preview");
    setReportOpen(false);
    setFocusPreviewTarget(null);
    setPendingCitationFilter(null);
    setRowsOpen(true);
  };

  const links = (id: string) => ({
    products: { csv: api.exportUrl(id, "csv", csvDelimiter), xlsx: api.exportUrl(id, "xlsx") },
    rejected: { csv: api.rejectedUrl(id, "csv", csvDelimiter), xlsx: api.rejectedUrl(id, "xlsx") },
  });

  const loadingPreview = <div className="stack"><TapeLoader text={t("common.loading")} /><div className="loading-rules" aria-hidden="true"><span /><span /><span /></div></div>;

  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try { return localStorage.getItem("pricor.sidebarCollapsed") === "1"; } catch { return false; }
  });
  const toggleSidebar = () => setSidebarCollapsed((prev) => {
    const next = !prev;
    try { localStorage.setItem("pricor.sidebarCollapsed", next ? "1" : "0"); } catch { /* ignore */ }
    return next;
  });
  const openFormatDrawer = () => { setMemoryOpen(false); setAssistantOpen(false); setGlobalAssistantOpen(false); setFormatOpen(true); };
  const openNotesDrawer = () => { setFormatOpen(false); setAssistantOpen(false); setGlobalAssistantOpen(false); setHighlightedMemoryId(null); setMemoryOpen(true); };
  const toggleGlobalAssistantDrawer = () => {
    setGlobalAssistantOpen((currentlyOpen) => {
      if (!currentlyOpen) {
        setFormatOpen(false);
        setMemoryOpen(false);
        setAssistantOpen(false);
      }
      return !currentlyOpen;
    });
  };
  const handleAssistantOpenChange = useCallback((next: boolean) => {
    if (next) {
      setFormatOpen(false);
      setMemoryOpen(false);
      setGlobalAssistantOpen(false);
    }
    setAssistantOpen(next);
  }, []);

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

  const previewSetFilter = preview.setFilter;
  useEffect(() => {
    if (!pendingCitationFilter || view !== "upload" || step !== "preview") return;
    if (session?.id !== pendingCitationFilter.sessionId) return;
    previewSetFilter(pendingCitationFilter.filter, pendingCitationFilter.rowNumber);
    setPendingCitationFilter(null);
  }, [pendingCitationFilter, view, step, session?.id, previewSetFilter]);

  const workspaceIdentityKey = `${workspaceLink ?? "local"}:${workspaceEpoch}`;
  const workspaceIdentityKeyRef = useRef(workspaceIdentityKey);
  workspaceIdentityKeyRef.current = workspaceIdentityKey;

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
    [api, memoryApi, remember, run, session],
  );

  return (
    // A click on a products download link (single file) counts as a download; the link itself is untouched.
    <div className={`shell${sidebarCollapsed ? " shell--collapsed" : ""}`} onClick={(event) => {
      const link = (event.target as HTMLElement).closest?.("a[href]");
      if (link && PRODUCTS_DOWNLOAD.test(link.getAttribute("href") ?? "")) {
        track("downloaded");
        triggerExportNudge();
      }
    }}>
      <Sidebar
        view={view}
        onNavigate={navigate}
        onOpenFormat={formatApi ? openFormatDrawer : undefined}
        formatHint={sidebarFormatHint}
        onOpenNotes={memoryApi ? openNotesDrawer : undefined}
        notesCount={memories.length}
        onOpenAssistant={assistantApi ? toggleGlobalAssistantDrawer : undefined}
        assistantOpen={globalAssistantOpen}
        collapsed={sidebarCollapsed}
        onToggleCollapse={toggleSidebar}
        hosted={workspaceOn}
      />
      {formatApi && dataReady && (
        <SideDrawer
          open={formatOpen}
          label={t("format.drawerTitle")}
          closeLabel={t("format.drawerClose")}
          onClose={() => setFormatOpen(false)}
          className="format-drawer"
        >
          <OutputFormatContainer api={formatApi} onChange={setSavedFormat} />
        </SideDrawer>
      )}
      {memoryApi && dataReady && (
        <MemoryPanelContainer
          key={`memory:${workspaceIdentityKey}`}
          api={memoryApi}
          open={memoryOpen}
          highlightedId={highlightedMemoryId}
          onClose={() => { setMemoryOpen(false); setHighlightedMemoryId(null); }}
          onMemoriesChange={setMemories}
        />
      )}
      {assistantApi && dataReady && (
        <AssistantContainer
          key={`assistant:${workspaceIdentityKey}`}
          api={assistantApi}
          open={globalAssistantOpen}
          onClose={() => setGlobalAssistantOpen(false)}
          screen={assistantScreen}
          sessionId={view === "home" ? null : session?.id ?? null}
          supplierName={view === "home" ? null : session?.supplier_name ?? null}
          fileName={view === "home" ? null : session?.file_name ?? null}
          canOpenCitation={canOpenCitation}
          onOpenCitation={openCitation}
        />
      )}
      <div className="main">
        {anonymousHosted && (
          <header className="app-topbar">
            <p className="app-topbar__note">{t("nudge.anonymousLine")}</p>
            <a className="app-topbar__signin" href="/ingresar">{t("nudge.signIn")}</a>
          </header>
        )}
        {view === "home" ? (
          <HomeContainer
            api={api}
            onUpload={() => navigate("upload")}
            onOpenFormat={formatApi ? openFormatDrawer : undefined}
            formatHint={sidebarFormatHint}
          />
        ) : (
        <>
        <div className="rail">
          {queue && <UploadQueueTray items={queue} busy={busy} {...(queueDone && { onContinueAnyway: continueQueueFileAnyway })} />}
          <Stepper steps={steps} onSelect={select} />
          {session && (
            <dl className="rail__session">
              <dt>{t("session.supplier")}</dt>
              <dd>{session.supplier_name}</dd>
              <dt>{t("session.file")}</dt>
              <dd>{session.file_name}</dd>
            </dl>
          )}
        </div>
        <main className="stage">
          <h1 ref={stageTitleRef} tabIndex={-1} className="stage__title">{queueDone ? t("queue.title.done") : showRemito ? t("remito.title") : showSigned ? t("remito.signed") : t(TITLES[step].title)}</h1>
          <p className="stage__lede">{queueDone ? t("queue.lede.done") : session && (showRemito || showSigned) ? t("remito.lede", { supplier: session.supplier_name, file: session.file_name }) : t(step === "upload" && hosted ? "lede.upload.hosted" : TITLES[step].lede)}</p>
          {resetPrompt && (
            <div
              ref={resetDialogRef}
              tabIndex={-1}
              className="workspace-switch reset-confirm"
              role="alertdialog"
              aria-labelledby="reset-confirm-body"
              onKeyDown={(event) => { if (event.key === "Escape") setResetPrompt(false); }}
            >
              <p id="reset-confirm-body">{t("reset.confirm.body")}</p>
              <div className="workspace-switch__actions">
                <Button className="button--danger" onClick={performResetToUpload}>{t("reset.confirm.yes")}</Button>
                <Button variant="quiet" onClick={() => setResetPrompt(false)}>{t("reset.confirm.cancel")}</Button>
              </div>
            </div>
          )}
          {session && <NoticeList notices={session.notices} compact={step !== "columns"} />}
          {error?.code === "not_a_price_list" && lastInputRef.current ? (
            <NotAPriceListNotice
              error={error}
              fileName={lastInputRef.current.file.name}
              busy={busy}
              onContinueAnyway={() => void upload({ ...lastInputRef.current!, continueAnyway: true })}
            />
          ) : (
            <ErrorBanner error={error ?? preview.error} />
          )}
          {failedHandoff && step === "upload" && !handoffReading && (
            <div className="actions">
              <Button
                variant="primary"
                disabled={busy}
                onClick={() => void startHandoffRef.current(failedHandoff)}
              >
                {t("upload.handoffRetry")}
              </Button>
            </div>
          )}
          {googleError && <div role="alert" className="error">{t("workspace.google.error")}</div>}
          {googlePasswordEmail !== null && (
            <div role="alert" className="error">
              {t("workspace.google.passwordRequired", { email: googlePasswordEmail })}{" "}
              <a href="/ingresar">{t("landing.nav.signIn")}</a>
            </div>
          )}
          {queue && !queueDone && session && !session.approved && (
            <div className="actions"><Button variant="quiet" disabled={busy} onClick={skipCurrent}>{t("queue.skip")}</Button></div>
          )}
          {busy && !handoffReading && (
            <div className="working" role="status">
              {step === "upload" ? (
                <span>{t(slowStart ? "common.working.slowStart" : hosted ? "common.working.hosted" : "common.working")}</span>
              ) : (
                <TapeLoader size="small" text={t(slowStart ? "common.working.slowStart" : hosted ? "common.working.hosted" : "common.working")} />
              )}
            </div>
          )}

          {switchPrompt && (
            <div
              ref={switchDialogRef}
              tabIndex={-1}
              className="workspace-switch"
              role="alertdialog"
              aria-labelledby="workspace-switch-body"
              onKeyDown={(event) => { if (event.key === "Escape") { setSwitchPrompt(false); continueWithWorkspace(); } }}
            >
              <p id="workspace-switch-body">{t("workspace.switch.body")}</p>
              <div className="workspace-switch__actions">
                <Button variant="primary" onClick={() => { setSwitchPrompt(false); void claimThenContinue(); }}>{t("workspace.switch.confirm")}</Button>
                <Button variant="quiet" onClick={() => { setSwitchPrompt(false); continueWithWorkspace(); }}>{t("workspace.switch.keep")}</Button>
              </div>
            </div>
          )}
          {googleConflict && (
            <div
              ref={googleConflictDialogRef}
              tabIndex={-1}
              className="workspace-switch"
              role="alertdialog"
              aria-labelledby="workspace-google-conflict-body"
              onKeyDown={(event) => { if (event.key === "Escape") updateGoogleConflict(null); }}
            >
              <p id="workspace-google-conflict-body">
                {t("workspace.google.conflict.body", { email: googleConflict.email })}
              </p>
              <div className="workspace-switch__actions">
                <Button
                  variant="primary"
                  disabled={busy}
                  onClick={() => void handleGoogleCredential(googleConflict.credential, "use_account")}
                >
                  {t("workspace.google.conflict.useAccount")}
                </Button>
                <Button
                  variant="quiet"
                  disabled={busy}
                  onClick={() => void handleGoogleCredential(googleConflict.credential, "link_current")}
                >
                  {t("workspace.google.conflict.linkCurrent")}
                </Button>
                <Button
                  variant="quiet"
                  disabled={busy}
                  onClick={() => updateGoogleConflict(null)}
                >
                  {t("workspace.google.conflict.cancel")}
                </Button>
              </div>
            </div>
          )}
          {step === "upload" && workspaceLink && (
            <WorkspacePanel
              link={workspaceLink}
              account={workspaceAccount}
              googleClientId={config?.google_client_id ?? null}
              busy={busy}
              onGoogleCredential={(cred) => void handleGoogleCredential(cred, "auto")}
              onUnlinkGoogle={() => void handleUnlinkGoogle()}
            />
          )}
          {queueDone && queue && (
            <>
              <QueueSummary
                items={queue}
                busy={busy}
                onDownload={combinedApi ? downloadCombined : undefined}
                onRestart={() => select("upload")}
              />
              {anonymousHosted && exportNudgeVisible && <SignInNudge onDismiss={dismissExportNudge} />}
            </>
          )}
          {step === "upload" && !queueDone && (
            <div className="upload-step">
              <UploadForm
                busy={busy}
                {...(handoffReading && { reading: { ...handoffReading, wait: t(slowStart ? "common.working.slowStart" : hosted ? "common.working.hosted" : "common.working") } })}
                onSubmit={upload}
                {...(combinedApi && { onSubmitMany: startQueue })}
                onInspectSheets={(file) => api.listSheets(file)}
                savedSuppliers={savedSuppliers}
                {...(sampleApi && {
                  onListSamples: () => sampleApi.listSamples(),
                  onLoadSample: (sample) => sampleApi.downloadSample(sample),
                })}
              />
            </div>
          )}
          {session?.mode === "reuse" && (step === "header" || step === "columns" || step === "questions") && (
            <p className="recognized">
              <span className="recognized__tick" aria-hidden="true">✓</span>
              <span>
                {session.based_on_approved_at
                  ? t("flow.recognizedOn", { date: formatDate(session.based_on_approved_at) })
                  : t("flow.recognized")}
              </span>
            </p>
          )}
          {step === "header" && session && (
            <HeaderChoice candidates={session.header.candidates} busy={busy} onChoose={chooseHeader} />
          )}
          {step === "columns" && session?.mode === "reuse" && session.based_on_plan_version !== null && (
            <ReuseBanner
              version={session.based_on_plan_version}
              supplier={session.supplier_name}
              changes={session.changes}
            />
          )}
          {step === "columns" && session && headerNeeded && (
            <div className="actions">
              <Button variant="quiet" disabled={busy} onClick={() => setStep("header")}>{t("flow.changeHeader")}</Button>
            </div>
          )}
          {step === "columns" && session && (
            <ColumnsTable
              key={session.columns.map((item) => `${item.role}:${item.decided_by}`).join(",")}
              columns={session.columns}
              issues={session.role_issues}
              busy={busy}
              sample={sample}
              onConfirm={confirmColumns}
            />
          )}
          {step === "questions" && session && (
            <>
              <QuestionsPanel
                questions={visibleQuestions}
                answers={effectiveAnswers}
                busy={busy || answeringCount > 0}
                blocked={session.status === "fx_rate_required"}
                onAnswer={answer}
                onContinue={async () => {
                  await answerQueueRef.current;
                  // The last answer may have reopened something; go where the server says.
                  const latest = sessionRef.current;
                  if (latest) setStep(stepAfterColumns(latest));
                }}
                memories={memories}
                note={session?.note}
                onRemember={memoryApi ? rememberSuggestion : undefined}
                onAsk={(questionId, message, history) => api.askQuestion(session.id, questionId, message, history)}
                sample={sample}
                columns={session.columns}
                finalCosts={finalCosts}
                initialReopened={reopenId}
                assistantOpen={assistantOpen}
                onAssistantOpenChange={handleAssistantOpenChange}
              />
              {session.fx && (
                <FxPanel fx={session.fx} busy={busy} onManual={setManualRate} onRefresh={refreshRate} />
              )}
              <div className="stage-tools">
                <Button variant="quiet" onClick={() => setStep("columns")}>{t("flow.detail")}</Button>
                <span className="saved" aria-live="polite">{answerSaved && answeringCount === 0 ? t("flow.saved") : ""}</span>
              </div>
            </>
          )}
          {showRemito &&
            session &&
            (preview.page ? (
              <RemitoSummary
                totals={preview.page.totals}
                supplier={session.supplier_name}
                comparison={comparison}
                assumptions={assumptions}
                signed={false}
                busy={busy}
                formatSummary={formatApi ? approveFormatSummary : undefined}
                onOpenFormat={formatApi ? openFormatDrawer : undefined}
                onChange={changeAssumption}
                onRows={openRows}
                onBack={previousStep ? () => select(previousStep.id) : undefined}
                onSign={approve}
              />
            ) : (
              loadingPreview
            ))}
          {showDetail &&
            (preview.page ? (
              <div className="stack">
                <CountsSummary
                  totals={preview.page.totals}
                  onRestoreIgnored={!session?.approved && api.resolveRows ? () => void handleRestoreIgnored() : undefined}
                  busy={restoringIgnored}
                />
                {session?.fx && (
                  <FxPanel fx={session.fx} busy={busy} onManual={setManualRate} onRefresh={refreshRate} readOnly={session.approved} />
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
                  fx={session?.fx ?? null}
                  filter={preview.filter}
                  onFilter={preview.setFilter}
                  readOnly={session?.approved}
                  revision={planRevision}
                  pageIdentity={preview.pageIdentity}
                  focusTarget={focusPreviewTarget}
                  onFocusRowConsumed={() => setFocusPreviewTarget(null)}
                  onLoadRowContext={api.getRowContext && session ? loadRowContext : undefined}
                  onResolveRows={!session?.approved && api.resolveRows ? handleResolveRows : undefined}
                />
                <section className="stack">
                  <h2 className="subtitle">{t("rejected.title", { count: preview.page.totals.rejected })}</h2>
                  <RejectedList rows={preview.page.totals.rejected_rows} />
                </section>
                <div className="actions">
                  <Button variant="primary" onClick={() => (session?.approved ? setStep("approve") : setRowsOpen(false))}>
                    {t("remito.rowsBack")}
                  </Button>
                </div>
              </div>
            ) : (
              loadingPreview
            ))}
          {showPreviewReport && session && (
            <div className="stack">
              <PriceChanges key={session.id} api={api} sessionId={session.id} supplierName={session.supplier_name} />
              <div className="actions">
                <Button variant="primary" onClick={() => setReportOpen(false)}>
                  {t("remito.rowsBack")}
                </Button>
              </div>
            </div>
          )}
          {showSigned &&
            session &&
            (preview.page ? (
              <div className="stack">
                <section className="remito__done" aria-label={t("remito.downloads")}>
                  <DownloadList links={links(session.id)} />
                  {memoryApi && session.note?.trim() && <SaveNoteOffer key={session.id} supplier={session.supplier_name} onSave={saveNote} />}
                  {anonymousHosted && exportNudgeVisible && <SignInNudge embedded onDismiss={dismissExportNudge} />}
                  <div className="actions">
                    {queue &&
                      (queue.some((item) => item.status === "pending") ? (
                        <Button variant="primary" disabled={busy} onClick={() => void importFrom(queue, queueIndex + 1)}>
                          {t("queue.next", { next: queue.findIndex((item, position) => position > queueIndex && item.status === "pending") + 1, total: queue.length })}
                        </Button>
                      ) : (
                        <Button variant="primary" onClick={() => importFrom(queue, queue.length)}>{t("queue.summaryButton")}</Button>
                      ))}
                    <Button variant={queue ? "quiet" : "primary"} onClick={() => navigate("home")}>{t("remito.home")}</Button>
                  </div>
                </section>
                <RemitoSummary
                  totals={preview.page.totals}
                  supplier={session.supplier_name}
                  comparison={comparison}
                  assumptions={assumptions}
                  signed
                  onReport={() => setApproveTab("report")}
                />
                <div className="approve-tabs" role="tablist" aria-label={t("approve.tabs")}>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={approveTab === "files"}
                    className={`button approve-tab${approveTab === "files" ? " approve-tab--active" : ""}`}
                    onClick={() => setApproveTab("files")}
                  >
                    {t("approve.tab.files")}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={approveTab === "report"}
                    className={`button approve-tab${approveTab === "report" ? " approve-tab--active" : ""}`}
                    onClick={() => setApproveTab("report")}
                  >
                    {t("approve.tab.report")}
                  </button>
                </div>
                {approveTab === "files" && sheets.products && sheets.products.header.length > 0 && <SheetPreview sheet={sheets.products} file="products" />}
                {approveTab === "files" && sheets.rejected && sheets.rejected.header.length > 0 && <SheetPreview sheet={sheets.rejected} file="rejected" />}
                <div role="tabpanel" hidden={approveTab !== "report"}>
                  <PriceChanges key={session.id} api={api} sessionId={session.id} supplierName={session.supplier_name} />
                </div>
              </div>
            ) : (
              loadingPreview
            ))}
          {previousStep && !showRemito && (
            <div className="step-nav">
              <Button variant="quiet" disabled={busy} onClick={() => select(previousStep.id)}>
                {t("step.back")}
              </Button>
            </div>
          )}
        </main>
        </>
        )}
      </div>
    </div>
  );
}
