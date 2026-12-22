import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../../shared/api/client";
import type { ColumnRole, CreateImportInput, Question, SessionState } from "../../shared/api/types";
import type { StepId } from "../../shared/ui/organisms/Stepper";
import { useCsvDelimiter } from "../../shared/lib/csvDelimiter";
import { useI18n } from "../../shared/i18n";
import type { PreviewFocusTarget } from "./PreviewTable";
import { firstStep, stepAfterColumns } from "./steps";
import type { ImportShellPort } from "./shellPort";
import type { PendingCitationFilter, QueueLoss, ResumeOutcome } from "./types";
import { useAnswerQueue } from "./useAnswerQueue";
import { useApproveShortcut } from "./useApproveShortcut";
import { useCitations } from "./useCitations";
import { useHandoff } from "./useHandoff";
import { useImportSession } from "./useImportSession";
import { useMemoryActions } from "./useMemoryActions";
import { useReviewData } from "./useReviewData";
import { useStageModel } from "./useStageModel";
import { useUploadQueue } from "./useUploadQueue";

/** Owns the import session and the calls to the API; the steps themselves are presentational. */
export function useImportFlow({ api, port }: { api: ApiClient; port: ImportShellPort }) {
  const { language } = useI18n();
  const {
    dataReady, workspaceLink, workspaceIdentityKeyRef, view, setView, expectsHandoff, track, citationJumpRef,
    exportNudge, account, apis, setMemories, drawers,
  } = port;
  const {
    session, setSession, sessionRef,
    step, setStep, stepRef,
    mountedRef, busyCountRef, creatingImportRef,
    busy, setBusy,
    starting, setStarting, slowStart,
    error, setError,
    generationRef,
    run,
  } = useImportSession();
  const [resetPrompt, setResetPrompt] = useState(false);
  const stageTitleRef = useRef<HTMLHeadingElement>(null);
  const resetDialogRef = useRef<HTMLDivElement>(null);
  const didMountRef = useRef(false);
  const [headerNeeded, setHeaderNeeded] = useState(false);
  // The columns step is hidden unless it needs the user; once shown it stays in the route back.
  const [columnsOpened, setColumnsOpened] = useState(false);
  useEffect(() => {
    if (step === "columns") setColumnsOpened(true);
  }, [step]);
  // True once the server has stored an answer given in this import.
  const [answerSaved, setAnswerSaved] = useState(false);
  // The server only lists open questions; answered ones are remembered here so they stay changeable.
  const [askedQuestions, setAskedQuestions] = useState<Question[]>([]);
  const [pendingCitationFilter, setPendingCitationFilter] = useState<PendingCitationFilter | null>(null);
  const [focusPreviewTarget, setFocusPreviewTarget] = useState<PreviewFocusTarget | null>(null);
  const [approveTab, setApproveTab] = useState<"files" | "report">("files");
  // The remito is the face of stage 3; the row table or comparison report opens only on request.
  const [rowsOpen, setRowsOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  // The question the remito's "Cambiar" sends the user back to.
  const [reopenId, setReopenId] = useState<string | null>(null);
  const { setAssistantOpen } = drawers;

  const {
    sample, setSample, sheets, savedSuppliers,
    rateChanged, setRateChanged, setResolutionRevision, resolutionNotice, setResolutionNotice, restoringIgnored,
    planRevision, preview, comparison, finalCosts,
    loadRowContext, handleResolveRows, handleRestoreIgnored,
  } = useReviewData({ api, session, step, dataReady, workspaceLink, suppliersApi: apis.suppliers, setError });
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
  const remember = (next: SessionState) => {
    sessionRef.current = next;
    setSession(next);
    setAskedQuestions((known) => {
      const fresh = next.questions.filter((item) => !known.some((old) => old.id === item.id));
      const updated = known.map((old) => next.questions.find((item) => item.id === old.id) ?? old);
      return [...updated, ...fresh];
    });
  };
  const { effectiveAnswers, answeringCount, answerQueueRef, answerFailuresRef, forgetLocalAnswers, resetAnswerQueue, answer } = useAnswerQueue({
    api, session, generationRef, stepRef, remember, setStep, setError, setAnswerSaved,
  });
  /** Puts a session on screen at the step it needs, dropping what belonged to the previous one. */
  const show = (created: SessionState) => {
    citationJumpRef.current += 1;
    exportNudge.hide();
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
    const needsHeader = created.status === "header_choice_required";
    setHeaderNeeded(needsHeader);
    setStep(needsHeader ? "header" : firstStep(created));
  };
  const open = (created: SessionState) => {
    show(created);
    track("import_started");
  };

  // The last single-file attempt, kept so "it is a price list, continue anyway" can resend exactly the same options.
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

  const [csvDelimiter] = useCsvDelimiter();
  const lastInputRef = useRef<CreateImportInput | null>(null);
  const { handoffReading, failedHandoff, setFailedHandoff, startHandoffRef } = useHandoff({
    api, language, expectsHandoff, dataReady, busy, googleConflict: account.conflict, googleConflictRef: account.conflictRef,
    sampleApi: apis.sample, mountedRef, busyCountRef, creatingImportRef, sessionRef, lastInputRef,
    run, resetQueue: () => resetQueue(), resetAnswerQueue, setView, setStarting, open,
  });
  const {
    combinedApi, queue, queueIndex, queueDone, hasActiveQueue, hasActiveQueueRef,
    importFrom, startQueue, continueQueueFileAnyway, markCurrent, skipCurrent, downloadCombined, resetQueue,
  } = useUploadQueue({
    api, language, csvDelimiter, generationRef, creatingImportRef, exportNudgeScopeRef: exportNudge.scopeRef,
    run, open, resetAnswerQueue, setStarting,
    clearFailedHandoff: () => setFailedHandoff(null),
    clearSession: () => {
      sessionRef.current = null;
      setSession(null);
      setHeaderNeeded(false);
      setSample(null);
      exportNudge.hide();
    },
    track, triggerExportNudge: exportNudge.trigger,
  });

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

  const { saveNote, rememberSuggestion } = useMemoryActions({ session, memoryApi: apis.memory, setMemories, language });

  function performResetToUpload() {
    citationJumpRef.current += 1;
    exportNudge.hide();
    setResetPrompt(false);
    setError(null);
    setFailedHandoff(null);
    account.resetNotices();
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

  /** Leaving the flow for the home view: drops what only made sense inside it. */
  function leaveForHome() {
    setError(null);
    setFailedHandoff(null);
    setResetPrompt(false);
  }

  // Column roles edited but not confirmed; the table reports them.
  const columnEditsRef = useRef<Record<number, ColumnRole>>({});
  const changeColumnEdits = useCallback((edits: Record<number, ColumnRole>) => {
    columnEditsRef.current = edits;
  }, []);
  // Files of a queue that were never uploaded exist only in this browser.
  const filesWaiting = queue?.some((item) => item.status === "pending") ?? false;
  const canPause = Boolean(api.activity && api.listUnfinishedImports && api.discardImport);

  /** "Continue later": saves what has not reached the server yet, and only then leaves. */
  const pause = (leave: () => void) => {
    const generation = generationRef.current;
    const failures = answerFailuresRef.current;
    const edits = columnEditsRef.current;
    return run(async () => {
      await answerQueueRef.current;
      const current = sessionRef.current;
      if (!current || generation !== generationRef.current || failures !== answerFailuresRef.current) return;
      if (Object.keys(edits).length > 0) {
        const next = await api.setRoles(current.id, edits);
        if (generation !== generationRef.current) return;
        remember(next);
        forgetLocalAnswers();
      }
      // A queue lives only in this browser: its waiting files and its combined download stay.
      if (!queue) performResetToUpload();
      leave();
    });
  };

  // Bumped by each resume, so the stage title takes focus once the flow is back on screen.
  const [resumed, setResumed] = useState(0);
  useEffect(() => {
    if (resumed) stageTitleRef.current?.focus();
  }, [resumed]);

  const backToFlow = () => {
    setView("upload");
    setResumed((count) => count + 1);
  };

  /** The import still in memory, brought up to date with the server; its queue and its step stay. */
  const refreshRetained = (found: SessionState) => {
    const moved = found.status !== sessionRef.current?.status;
    remember(found);
    forgetLocalAnswers();
    // Rows can be fixed in another tab without the plan changing: the preview is always read again.
    setResolutionRevision((value) => value + 1);
    if (found.approved) {
      markCurrent({ status: "approved", sessionId: found.id, accepted: preview.page?.totals.accepted ?? 0 });
      setStep("approve");
    } else if (moved) {
      const needsHeader = found.status === "header_choice_required";
      setHeaderNeeded((needed) => needed || needsHeader);
      setStep(needsHeader ? "header" : firstStep(found));
    }
  };

  const resume = async (id: string): Promise<ResumeOutcome> => {
    if (creatingImportRef.current) return "busy";
    // Navigating, choosing a step or opening another import bumps this: a late reply is then ignored.
    const ticket = (citationJumpRef.current += 1);
    try {
      await answerQueueRef.current;
      const found = await api.getImport(id);
      if (ticket !== citationJumpRef.current) return "superseded";
      const retained = sessionRef.current?.id === id;
      if (retained) refreshRetained(found);
      if (found.approved) return "approved";
      if (!retained) {
        performResetToUpload();
        show(found);
      }
      const answered = found.answered_questions ?? [];
      setAskedQuestions([...answered, ...found.questions.filter((item) => !answered.some((old) => old.id === item.id))]);
      if (!retained) setColumnsOpened(found.columns.some((item) => item.decided_by === "user"));
      backToFlow();
      return "opened";
    } catch (failure) {
      if (ticket !== citationJumpRef.current) return "superseded";
      return failure instanceof ApiError && failure.status === 404 ? "gone" : "failed";
    }
  };

  /** The import was deleted from Home: nothing of it may stay in memory. */
  const discarded = (id: string) => {
    if (sessionRef.current?.id === id) performResetToUpload();
  };
  // What a queue would lose if it were dropped now: files not uploaded, and the single download of the approved ones.
  const queueLoss: QueueLoss | null =
    hasActiveQueue && queue !== null && queue.some((item) => item.status === "pending" || item.status === "approved")
      ? { files: filesWaiting, combined: queue.some((item) => item.status === "approved") }
      : null;
  const resumeDropsQueue = (id: string) => (sessionRef.current?.id !== id ? queueLoss : null);
  const discardDropsQueue = (id: string) => (sessionRef.current?.id === id ? queueLoss : null);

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

  const {
    steps, previousStep, visibleQuestions, assumptions, changeAssumption,
    showRemito, showSigned, showDetail, showPreviewReport,
  } = useStageModel({
    session, step, headerNeeded, columnsOpened, queueDone, rowsOpen, reportOpen,
    askedQuestions, effectiveAnswers, select, setReopenId,
  });

  useApproveShortcut({
    // The controller outlives the flow's screen: nothing may be signed while the remito is not on it.
    suspended: port.suspendShortcuts || view !== "upload", session, busy, showDetail, showPreviewReport, showRemito,
    hasPreviewPage: Boolean(preview.page), closeRows: () => setRowsOpen(false), closeReport: () => setReportOpen(false), approve,
  });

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

  const previewSetFilter = preview.setFilter;
  const { canOpenCitation, openCitation } = useCitations({
    api, memoryApi: apis.memory, session, view, step, starting, hasActiveQueue, hasActiveQueueRef, creatingImportRef,
    sessionRef, mountedRef, citationJumpRef, workspaceIdentityKeyRef, pendingCitationFilter, previewSetFilter,
    remember, run, setView, setStep, setFormatOpen: drawers.setFormatOpen, setMemoryOpen: drawers.setMemoryOpen,
    setAssistantOpen, setGlobalAssistantOpen: drawers.setGlobalAssistantOpen,
    setHighlightedMemoryId: drawers.setHighlightedMemoryId, setApproveTab, setRowsOpen, setReportOpen,
    setFocusPreviewTarget, setPendingCitationFilter,
  });

  // Data access stays in the controller; the stage only calls these.
  const inspectSheets: ApiClient["listSheets"] = (file) => api.listSheets(file);
  const askQuestion: ApiClient["askQuestion"] = (id, questionId, message, history) => api.askQuestion(id, questionId, message, history);

  return {
    api, port,
    // What the shell reads.
    session, step, busy, setBusy, busyCountRef, error, setError, run, select, performResetToUpload, leaveForHome,
    canOpenCitation, openCitation,
    // Leaving an import half done and coming back to it.
    canPause, pause, resume, discarded, resumeDropsQueue, discardDropsQueue, filesWaiting, changeColumnEdits,
    // What the stage renders.
    stageTitleRef, resetDialogRef, resetPrompt, setResetPrompt, setStep,
    queue, queueIndex, queueDone, continueQueueFileAnyway, skipCurrent, startQueue, importFrom, combinedApi, downloadCombined,
    steps, previousStep, visibleQuestions, assumptions, changeAssumption,
    showRemito, showSigned, showDetail, showPreviewReport,
    lastInputRef, upload, failedHandoff, handoffReading, startHandoffRef, slowStart,
    savedSuppliers, headerNeeded, chooseHeader, sample, confirmColumns,
    effectiveAnswers, answeringCount, answerSaved, finalCosts, reopenId, answer, answerQueueRef, sessionRef,
    rememberSuggestion, saveNote, setManualRate, refreshRate,
    preview, comparison, restoringIgnored, rateChanged, resolutionNotice, planRevision,
    focusPreviewTarget, setFocusPreviewTarget, handleRestoreIgnored, loadRowContext, handleResolveRows,
    openRows, setRowsOpen, setReportOpen, sheets, links, approve, approveTab, setApproveTab,
    inspectSheets, askQuestion,
  };
}

export type ImportFlowController = ReturnType<typeof useImportFlow>;
