import { useEffect, useRef, useState } from "react";
import { ApiError, type MemoryApiClient } from "../api/client";
import type { Memory } from "../api/types";
import { MemoryPanel } from "../components/organisms/MemoryPanel";
import { SideDrawer } from "../components/organisms/SideDrawer";
import { useI18n } from "../i18n";
import { describeError } from "../i18n/serverText";

interface Props {
  api: MemoryApiClient;
  open: boolean;
  onClose(): void;
  highlightedId?: string | null;
  onMemoriesChange?(memories: Memory[]): void;
}

export function MemoryPanelContainer({ api, open, onClose, highlightedId = null, onMemoriesChange }: Props) {
  const { t, language } = useI18n();
  const describe = (failure: unknown) =>
    failure instanceof ApiError
      ? failure.status === 503 ? t("memory.unavailable") : describeError(failure, language)
      : failure instanceof Error ? failure.message : String(failure);
  const [memories, setMemories] = useState<Memory[]>([]);
  const memoriesRef = useRef<Memory[]>([]);
  const loadIdRef = useRef(0);
  const loadedOnceRef = useRef(false);
  const mountedRef = useRef(true);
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
    const requestId = ++loadIdRef.current;
    loadedOnceRef.current = false;
    setLoading(true);
    api.listMemories()
      .then((items) => {
        if (active && requestId === loadIdRef.current) {
          loadedOnceRef.current = true;
          publish(items);
        }
      })
      .catch((failure: unknown) => {
        if (!active || requestId !== loadIdRef.current) return;
        setError(describe(failure));
      })
      .finally(() => {
        if (active && requestId === loadIdRef.current) setLoading(false);
      });
    return () => { active = false; };
    // The API instance is stable for the app lifetime; memory is loaded on mount and refreshed on missing citations.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  useEffect(() => {
    if (!open || !highlightedId) return;
    if (memoriesRef.current.some((item) => item.id === highlightedId)) return;
    let active = true;
    const requestId = ++loadIdRef.current;
    setLoading(true);
    setError(null);
    api.listMemories()
      .then((items) => {
        if (active && requestId === loadIdRef.current) {
          loadedOnceRef.current = true;
          publish(items);
        }
      })
      .catch((failure: unknown) => {
        if (!active || requestId !== loadIdRef.current) return;
        setError(describe(failure));
      })
      .finally(() => {
        if (active && requestId === loadIdRef.current) setLoading(false);
      });
    return () => {
      active = false;
      if (requestId === loadIdRef.current) {
        loadIdRef.current += 1;
        if (mountedRef.current) setLoading(false);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, open, highlightedId]);

  async function mutate(action: () => Promise<Memory[]>) {
    const needReconcile = !loadedOnceRef.current;
    const requestId = ++loadIdRef.current;
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      if (needReconcile) {
        try {
          const reconciled = await api.listMemories();
          if (mountedRef.current && requestId === loadIdRef.current) {
            loadedOnceRef.current = true;
            publish(reconciled);
          }
        } catch {
          if (mountedRef.current && requestId === loadIdRef.current) {
            publish(next);
          }
        }
      } else if (mountedRef.current && requestId === loadIdRef.current) {
        publish(next);
      }
    } catch (failure) {
      if (mountedRef.current) setError(describe(failure));
    } finally {
      if (mountedRef.current) {
        setBusy(false);
        if (requestId === loadIdRef.current) setLoading(false);
      }
    }
  }

  return (
    <SideDrawer open={open} label={t("memory.title")} closeLabel={t("memory.close")} onClose={onClose} className="memory-drawer">
      <MemoryPanel
        memories={memories}
        loading={loading}
        busy={busy}
        error={error}
        highlightedId={highlightedId}
        onAdd={(text, supplierName) => void mutate(async () => [...memories, await api.createMemoryNote(text, supplierName)])}
        onEdit={(id, text) => void mutate(async () => {
          const updated = await api.editMemory(id, text);
          return memories.map((item) => item.id === id ? updated : item);
        })}
        onDelete={(id) => void mutate(async () => {
          await api.deleteMemory(id);
          return memories.filter((item) => item.id !== id);
        })}
      />
    </SideDrawer>
  );
}
