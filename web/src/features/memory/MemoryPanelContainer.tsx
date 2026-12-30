import { useEffect, useRef, useState } from "react";
import { ApiError, type MemoryApiClient } from "../../shared/api/client";
import type { Memory } from "../../shared/api/types";
import { MemoryPanel } from "./MemoryPanel";
import { SideDrawer } from "../../shared/ui/organisms/SideDrawer";
import { useI18n } from "../../shared/i18n";
import { describeError, describeFailure } from "../../shared/i18n/serverText";

interface Props {
  api: MemoryApiClient;
  open: boolean;
  onClose(): void;
  savedSuppliers?: string[];
  initialSupplier?: string | null;
  refreshVersion?: number;
  highlightedId?: string | null;
  onMemoriesChange?(memories: Memory[]): void;
}

export function MemoryPanelContainer({
  api,
  open,
  onClose,
  savedSuppliers = [],
  initialSupplier = null,
  refreshVersion = 0,
  highlightedId = null,
  onMemoriesChange,
}: Props) {
  const { t, language } = useI18n();
  const describe = (failure: unknown) =>
    failure instanceof ApiError
      ? failure.status === 503 ? t("memory.unavailable") : describeError(failure, language)
      : describeFailure(failure, language);
  const [memories, setMemories] = useState<Memory[]>([]);
  const memoriesRef = useRef<Memory[]>([]);
  const readSeqRef = useRef(0);
  const writeEpochRef = useRef(0);
  const pendingWritesRef = useRef(0);
  const readInFlightRef = useRef(false);
  const needsRefreshAfterWriteRef = useRef(false);
  const loadedOnceRef = useRef(false);
  const mountedRef = useRef(true);
  const openRef = useRef(open);
  openRef.current = open;
  const highlightedIdRef = useRef(highlightedId);
  highlightedIdRef.current = highlightedId;
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  function publish(next: Memory[]) {
    memoriesRef.current = next;
    setMemories(next);
    onMemoriesChange?.(next);
  }

  useEffect(() => {
    let active = true;
    const seq = ++readSeqRef.current;
    const epochAtStart = writeEpochRef.current;
    loadedOnceRef.current = false;
    readInFlightRef.current = true;
    setLoading(true);
    api.listMemories()
      .then((items) => {
        if (
          active &&
          seq === readSeqRef.current &&
          epochAtStart === writeEpochRef.current &&
          pendingWritesRef.current === 0
        ) {
          loadedOnceRef.current = true;
          publish(items);
        }
      })
      .catch((failure: unknown) => {
        if (!active || seq !== readSeqRef.current || epochAtStart !== writeEpochRef.current) return;
        setError(describe(failure));
      })
      .finally(() => {
        if (seq === readSeqRef.current) {
          readInFlightRef.current = false;
          if (active) setLoading(false);
        }
      });
    return () => {
      active = false;
      if (seq === readSeqRef.current) {
        readSeqRef.current += 1;
        readInFlightRef.current = false;
      }
    };
    // The API instance is stable for the app lifetime; memory is loaded on mount, when suppliers mutate, and on missing citations.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, refreshVersion]);

  useEffect(() => {
    if (!open) return;
    const needsCitationLoad = Boolean(
      highlightedId && !memoriesRef.current.some((item) => item.id === highlightedId),
    );
    const needsRecoveryLoad = !loadedOnceRef.current && !readInFlightRef.current;
    if (!needsCitationLoad && !needsRecoveryLoad) return;

    if (pendingWritesRef.current > 0) {
      // Never race an in-flight write; reconcile as soon as the write settles.
      needsRefreshAfterWriteRef.current = true;
      return;
    }

    let active = true;
    const seq = ++readSeqRef.current;
    const epochAtStart = writeEpochRef.current;
    readInFlightRef.current = true;
    setLoading(true);
    setError(null);
    api.listMemories()
      .then((items) => {
        if (
          active &&
          seq === readSeqRef.current &&
          epochAtStart === writeEpochRef.current &&
          pendingWritesRef.current === 0
        ) {
          loadedOnceRef.current = true;
          publish(items);
        }
      })
      .catch((failure: unknown) => {
        if (!active || seq !== readSeqRef.current || epochAtStart !== writeEpochRef.current) return;
        setError(describe(failure));
      })
      .finally(() => {
        if (seq === readSeqRef.current) {
          readInFlightRef.current = false;
          if (active) setLoading(false);
        }
      });
    return () => {
      active = false;
      if (seq === readSeqRef.current) {
        readSeqRef.current += 1;
        readInFlightRef.current = false;
        if (mountedRef.current) setLoading(false);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, open, highlightedId]);

  async function mutate(runWrite: () => Promise<(current: Memory[]) => Memory[]>) {
    pendingWritesRef.current += 1;
    writeEpochRef.current += 1;
    readSeqRef.current += 1;
    readInFlightRef.current = false;
    setBusy(true);
    setError(null);
    let confirmed = false;
    try {
      const apply = await runWrite();
      confirmed = true;
      if (mountedRef.current) {
        publish(apply(memoriesRef.current));
      }
    } catch (failure) {
      if (!confirmed && mountedRef.current) setError(describe(failure));
    } finally {
      pendingWritesRef.current = Math.max(0, pendingWritesRef.current - 1);
      const deferredRefresh = needsRefreshAfterWriteRef.current;
      const missingHighlighted = Boolean(
        openRef.current &&
          highlightedIdRef.current &&
          !memoriesRef.current.some((item) => item.id === highlightedIdRef.current),
      );
      const shouldReconcile =
        mountedRef.current &&
        pendingWritesRef.current === 0 &&
        ((deferredRefresh && openRef.current) ||
          (confirmed && (!loadedOnceRef.current || missingHighlighted)));

      if (deferredRefresh && pendingWritesRef.current === 0) {
        needsRefreshAfterWriteRef.current = false;
      }

      if (shouldReconcile) {
        const reconcileSeq = ++readSeqRef.current;
        const reconcileEpoch = writeEpochRef.current;
        readInFlightRef.current = true;
        try {
          const reconciled = await api.listMemories();
          if (
            mountedRef.current &&
            reconcileSeq === readSeqRef.current &&
            reconcileEpoch === writeEpochRef.current &&
            pendingWritesRef.current === 0
          ) {
            loadedOnceRef.current = true;
            publish(reconciled);
          }
        } catch {
          // Keep the already-published state and any write error if reconciliation fails.
        } finally {
          if (reconcileSeq === readSeqRef.current) {
            readInFlightRef.current = false;
          }
        }
      }

      if (mountedRef.current) {
        setBusy(pendingWritesRef.current > 0);
        if (!readInFlightRef.current) setLoading(false);
      }
    }
  }

  return (
    <SideDrawer open={open} label={t("memory.title")} closeLabel={t("memory.close")} onClose={onClose} className="memory-drawer">
      <MemoryPanel
        memories={memories}
        savedSuppliers={savedSuppliers}
        initialSupplier={initialSupplier}
        loading={loading}
        busy={busy}
        error={error}
        highlightedId={highlightedId}
        onAdd={(text, supplierName) => void mutate(async () => {
          const created = await api.createMemoryNote(text, supplierName);
          return (current) => (current.some((item) => item.id === created.id) ? current : [...current, created]);
        })}
        onEdit={(id, text) => void mutate(async () => {
          const updated = await api.editMemory(id, text);
          return (current) => current.map((item) => (item.id === id ? updated : item));
        })}
        onDelete={(id) => void mutate(async () => {
          await api.deleteMemory(id);
          return (current) => current.filter((item) => item.id !== id);
        })}
      />
    </SideDrawer>
  );
}
