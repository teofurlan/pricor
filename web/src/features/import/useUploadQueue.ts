import { useRef, useState, type MutableRefObject } from "react";
import type { ApiClient, ApiError, CombinedExportApiClient, ExportFile } from "../../shared/api/client";
import type { ImportProgressStage, Language, SessionState } from "../../shared/api/types";
import { describeFailure } from "../../shared/i18n/serverText";
import { saveBlob } from "../../shared/lib/saveBlob";
import type { QueueDraft } from "./UploadForm";
import type { QueueItem } from "./UploadQueueTray";

type Options = {
  api: ApiClient;
  whenWorkspaceReady(): Promise<void>;
  language: Language;
  csvDelimiter: string;
  generationRef: MutableRefObject<number>;
  creatingImportRef: MutableRefObject<boolean>;
  exportNudgeScopeRef: MutableRefObject<number>;
  run: (action: () => Promise<void>) => Promise<boolean>;
  open: (created: SessionState) => void;
  resetAnswerQueue: () => void;
  setStarting: (starting: boolean) => void;
  setImportStage: (stage: ImportProgressStage | null) => void;
  clearFailedHandoff: () => void;
  /** The queue ran out of files: nothing is under review any more. */
  clearSession: () => void;
  track: (event: "downloaded") => void;
  triggerExportNudge: (expectedScope?: number) => void;
};

/** Several files: each one stays its own import; the queue only lives here in the client. */
export function useUploadQueue({
  api, whenWorkspaceReady, language, csvDelimiter, generationRef, creatingImportRef, exportNudgeScopeRef,
  run, open, resetAnswerQueue, setStarting, setImportStage, clearFailedHandoff, clearSession, track, triggerExportNudge,
}: Options) {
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
    clearFailedHandoff();
    return run(async () => {
      try {
        // Before the queue shows: a workspace that cannot be opened is one error, not a failed file each.
        await whenWorkspaceReady();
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
            const input = {
              file: list[index].file,
              supplierName: list[index].supplierName,
              sheet: list[index].sheet,
              language: list[index].language ?? language,
              ...(list[index].forceFirstImport && { forceFirstImport: true }),
              ...(list[index].continueAnyway && { continueAnyway: true }),
            };
            const created = typeof api.createImportWithProgress === "function"
              ? await api.createImportWithProgress(input, setImportStage)
              : await api.createImport(input);
            if (generation === generationRef.current) open(created);
            return;
          } catch (failure) {
            if (generation !== generationRef.current) return;
            const reason = describeFailure(failure, language);
            const rejection = (failure as ApiError | null)?.code === "not_a_price_list" ? ((failure as ApiError).details ?? {}) : null;
            list = list.map((item, position) => (position === index ? { ...item, status: "failed", error: reason, rejection } : item));
          } finally {
            setStarting(false);
          }
        }
        setQueue(list);
        clearSession();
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
      saveBlob(blob, fileName);
    });

  function resetQueue() {
    setQueue(null);
    setQueueIndex(0);
    setQueueDone(false);
  }

  return {
    combinedApi, queue, queueIndex, queueDone, hasActiveQueue, hasActiveQueueRef,
    importFrom, startQueue, continueQueueFileAnyway, markCurrent, skipCurrent, downloadCombined, resetQueue,
  };
}
