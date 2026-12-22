import { useEffect, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../../shared/api/client";
import type { UnfinishedImport } from "../../shared/api/types";
import type { QueueLoss, UnfinishedAction, UnfinishedListProps, UnfinishedNotice } from "./UnfinishedList";

/** What resuming led to; the import flow reports it. */
export type ResumeResult = "opened" | "superseded" | UnfinishedNotice;

export interface UnfinishedOptions {
  api: ApiClient;
  /** False until the workspace exists; asking for data before that is refused. */
  dataReady: boolean;
  onResume?: (id: string) => Promise<ResumeResult>;
  onDiscarded?: (id: string) => void;
  resumeDropsQueue?: (id: string) => QueueLoss | null;
  discardDropsQueue?: (id: string) => QueueLoss | null;
  /** An import turned out to be approved already, so the approved lists are stale. */
  onFoundApproved(): void;
}

/** The unfinished imports and what can be done with them; null when the app cannot offer it. */
export function useUnfinishedImports({
  api, dataReady, onResume, onDiscarded, resumeDropsQueue, discardDropsQueue, onFoundApproved,
}: UnfinishedOptions): UnfinishedListProps | null {
  const enabled = Boolean(api.listUnfinishedImports && api.discardImport && onResume);
  const [items, setItems] = useState<UnfinishedImport[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [working, setWorking] = useState<UnfinishedListProps["working"]>(null);
  const workingRef = useRef(false);
  const [discardFailedId, setDiscardFailedId] = useState<string | null>(null);
  const [notice, setNotice] = useState<UnfinishedListProps["notice"]>(null);
  const [discarded, setDiscarded] = useState(false);
  // Rows known to be gone: a list asked for before that may still arrive with them.
  const removedRef = useRef(new Set<string>());

  useEffect(() => {
    if (!enabled || !dataReady) return;
    let cancelled = false;
    api.listUnfinishedImports!().then(
      (found) => {
        if (cancelled) return;
        setItems(found.filter((item) => !removedRef.current.has(item.id)));
        setLoadFailed(false);
      },
      () => {
        if (!cancelled) setLoadFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [api, enabled, dataReady, attempt]);

  const retry = () => {
    setLoadFailed(false);
    setAttempt((count) => count + 1);
  };

  const remove = (id: string) => {
    removedRef.current.add(id);
    setItems((current) => current.filter((item) => item.id !== id));
  };

  /** The row no longer matches the server: drop it, say why and read the list again. */
  const drop = (id: string, code: "gone" | "approved") => {
    remove(id);
    setNotice({ code });
    setAttempt((count) => count + 1);
    if (code === "approved") onFoundApproved();
  };

  /** One request at a time, so a double click does nothing twice. */
  const perform = async (id: string, action: UnfinishedAction, task: () => Promise<void>) => {
    if (workingRef.current) return;
    workingRef.current = true;
    setWorking({ id, action });
    setDiscardFailedId(null);
    setNotice(null);
    setDiscarded(false);
    try {
      await task();
    } finally {
      workingRef.current = false;
      setWorking(null);
    }
  };

  const resume = (id: string) =>
    void perform(id, "resume", async () => {
      const result = await onResume!(id);
      if (result === "gone" || result === "approved") drop(id, result);
      else if (result === "failed" || result === "busy") setNotice({ code: result });
    });

  const discard = (id: string) =>
    void perform(id, "discard", async () => {
      try {
        await api.discardImport!(id);
      } catch (failure) {
        const status = failure instanceof ApiError ? failure.status : null;
        if (status === 404) {
          onDiscarded?.(id);
          drop(id, "gone");
        } else if (status === 409) drop(id, "approved");
        else setDiscardFailedId(id);
        return;
      }
      onDiscarded?.(id);
      remove(id);
      setDiscarded(true);
    });

  if (!enabled) return null;
  return {
    items, loadFailed, working, discardFailedId, notice, discarded,
    onRetry: retry,
    onResume: resume,
    onDiscard: discard,
    resumeDropsQueue: (id) => resumeDropsQueue?.(id) ?? null,
    discardDropsQueue: (id) => discardDropsQueue?.(id) ?? null,
  };
}
