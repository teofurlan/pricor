import { useEffect, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../../shared/api/client";
import type { ColumnRole, CreateImportInput, Question, SessionState } from "../../shared/api/types";
import type { StepId } from "../../shared/ui/organisms/Stepper";
import { useCsvDelimiter } from "../../shared/lib/csvDelimiter";
import { useI18n } from "../../shared/i18n";
import type { PreviewFocusTarget } from "./PreviewTable";
import { firstStep, stepAfterColumns } from "./steps";
import type { ImportShellPort } from "./shellPort";
import type { ApproveTab, PendingCitationFilter } from "./types";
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
    dataReady, whenWorkspaceReady, workspaceLink, workspaceIdentityKeyRef, view, setView, expectsHandoff, track, citationJumpRef,
    exportNudge, account, apis, setMemories, drawers, suppliersRefreshVersion,
  } = port;
  const {
    session, setSession, sessionRef,
    step, setStep, stepRef,
    mountedRef, busyCountRef, creatingImportRef,
    busy, setBusy,
    starting, setStarting, importStage, setImportStage, slowStart,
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
  // Every question of this import, open or answered, so the answered ones stay changeable.
  const [askedQuestions, setAskedQuestions] = useState<Question[]>([]);
  const [pendingCitationFilter, setPendingCitationFilter] = useState<PendingCitationFilter | null>(null);
  const [focusPreviewTarget, setFocusPreviewTarget] = useState<PreviewFocusTarget | null>(null);
  const [approveTab, setApproveTab] = useState<ApproveTab>("files");
  // Kept here so that a visit to the output format does not lose it.
  const [storeFile, setStoreFile] = useState<{ sessionId: string; file: File } | null>(null);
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
  } = useReviewData({ api, session, step, dataReady, workspaceLink, suppliersApi: apis.suppliers, suppliersRefreshVersion, setError });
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
      const asOpen = (item: Question) => next.questions.find((open) => open.id === item.id) ?? item;
      const isNew = (item: Question) => !known.some((old) => old.id === item.id);
      // Answers reused from an earlier list were never open here: the server sends their question.
      const answered = (next.answered_questions ?? []).filter(isNew);
      const fresh = next.questions.filter((item) => isNew(item) && !answered.some((old) => old.id === item.id));
      return [...[...known, ...answered].map(asOpen), ...fresh];
    });
  };
  const { effectiveAnswers, answeringCount, answerQueueRef, forgetLocalAnswers, resetAnswerQueue, answer } = useAnswerQueue({
    api, session, generationRef, stepRef, remember, setStep, setError, setAnswerSaved,
  });
  const open = (created: SessionState) => {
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
    track("import_started");
    const needsHeader = created.status === "header_choice_required";
    setHeaderNeeded(needsHeader);
    setStep(needsHeader ? "header" : firstStep(created));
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
        await whenWorkspaceReady();
        const created = typeof api.createImportWithProgress === "function"
          ? await api.createImportWithProgress(input, setImportStage)
          : await api.createImport(input);
        open(created);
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
    api, language, expectsHandoff, dataReady, whenWorkspaceReady, busy, googleConflict: account.conflict, googleConflictRef: account.conflictRef,
    sampleApi: apis.sample, mountedRef, busyCountRef, creatingImportRef, sessionRef, lastInputRef,
    run, resetQueue: () => resetQueue(), resetAnswerQueue, setView, setStarting, setImportStage, open,
  });
  const {
    combinedApi, queue, queueIndex, queueDone, hasActiveQueue, hasActiveQueueRef,
    importFrom, startQueue, continueQueueFileAnyway, markCurrent, skipCurrent, downloadCombined, resetQueue,
  } = useUploadQueue({
    api, whenWorkspaceReady, language, csvDelimiter, generationRef, creatingImportRef, exportNudgeScopeRef: exportNudge.scopeRef,
    run, open, resetAnswerQueue, setStarting, setImportStage,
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

  /** An import or queue that a reset would throw away. */
  const hasUnsavedWork = (session !== null && !session.approved) || (queue !== null && !queueDone);

  function select(id: StepId) {
    citationJumpRef.current += 1;
    setError(null);
    if (id === "upload") {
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
    suspended: port.suspendShortcuts, session, busy, showDetail, showPreviewReport, showRemito,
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
    remember, run, setView, setStep, setMemoryOpen: drawers.setMemoryOpen,
    setAssistantOpen, setGlobalAssistantOpen: drawers.setGlobalAssistantOpen,
    setHighlightedMemoryId: drawers.setHighlightedMemoryId, setApproveTab, setRowsOpen, setReportOpen,
    setFocusPreviewTarget, setPendingCitationFilter,
  });

  // Data access stays in the controller; the stage only calls these.
  const inspectSheets: ApiClient["listSheets"] = async (file) => {
    await whenWorkspaceReady();
    return api.listSheets(file);
  };
  const askQuestion: ApiClient["askQuestion"] = (id, questionId, message, history) => api.askQuestion(id, questionId, message, history);

  const reconcileActiveSession = () => {
    const active = sessionRef.current;
    if (!active) return;
    const expectedId = active.id;
    void api.getImport(expectedId).then(
      (fresh) => {
        if (mountedRef.current && sessionRef.current?.id === expectedId) {
          remember(fresh);
        }
      },
      (failure) => {
        if (
          mountedRef.current &&
          sessionRef.current?.id === expectedId &&
          failure instanceof ApiError &&
          failure.status === 404
        ) {
          performResetToUpload();
        }
      },
    );
  };

  return {
    api, port,
    // What the shell reads.
    session, step, busy, setBusy, busyCountRef, error, setError, run, select, performResetToUpload, leaveForHome,
    reconcileActiveSession,
    canOpenCitation, openCitation, hasUnsavedWork,
    // What the stage renders.
    stageTitleRef, resetDialogRef, resetPrompt, setResetPrompt, setStep,
    queue, queueIndex, queueDone, continueQueueFileAnyway, skipCurrent, startQueue, importFrom, combinedApi, downloadCombined,
    steps, previousStep, visibleQuestions, assumptions, changeAssumption,
    showRemito, showSigned, showDetail, showPreviewReport,
    lastInputRef, upload, failedHandoff, handoffReading, startHandoffRef, starting, importStage, slowStart,
    savedSuppliers, headerNeeded, chooseHeader, sample, confirmColumns,
    effectiveAnswers, answeringCount, answerSaved, finalCosts, reopenId, answer, answerQueueRef, sessionRef,
    rememberSuggestion, saveNote, setManualRate, refreshRate,
    preview, comparison, restoringIgnored, rateChanged, resolutionNotice, planRevision,
    focusPreviewTarget, setFocusPreviewTarget, handleRestoreIgnored, loadRowContext, handleResolveRows,
    openRows, setRowsOpen, setReportOpen, sheets, links, approve, approveTab, setApproveTab, storeFile, setStoreFile,
    inspectSheets, askQuestion,
  };
}

export type ImportFlowController = ReturnType<typeof useImportFlow>;
