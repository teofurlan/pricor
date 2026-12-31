import { useEffect, useState } from "react";
import type { ApiClient } from "../../shared/api/client";
import type { Activity, CheapestChange } from "../../shared/api/types";
import { HomeView } from "./HomeView";

export interface HomeContainerProps {
  api: ApiClient;
  /** False until the hosted workspace exists; requests before that are refused. */
  dataReady: boolean;
  onUpload(): void;
  onOpenFormat?: () => void;
  onOpenSuppliers?: () => void;
  onOpenComparedProduct?: (id: string) => void;
  formatHint?: string;
}

/**
 * Loads the recent activity every time Home is shown, so a list approved a moment ago appears
 * when the user comes back. A failure never blocks loading a list.
 */
export function HomeContainer({ api, dataReady, onUpload, onOpenFormat, onOpenSuppliers, onOpenComparedProduct, formatHint }: HomeContainerProps) {
  const [activity, setActivity] = useState<Activity | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [cheapest, setCheapest] = useState<CheapestChange[]>([]);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!dataReady) return;
    let cancelled = false;
    const load = api.activity;
    if (!load) {
      setState("error");
      return;
    }
    setState("loading");
    load.call(api).then(
      (result) => {
        if (cancelled) return;
        setActivity(result);
        setState("ready");
      },
      () => {
        if (!cancelled) setState("error");
      },
    );
    return () => {
      cancelled = true;
    };
  }, [api, dataReady, attempt]);

  // Apart from the activity: it reads other data, and Home is complete without it.
  useEffect(() => {
    if (!dataReady || !api.recentCheapestChanges) return;
    let cancelled = false;
    api.recentCheapestChanges().then(
      (result) => { if (!cancelled) setCheapest(result.changes); },
      () => { if (!cancelled) setCheapest([]); },
    );
    return () => { cancelled = true; };
  }, [api, dataReady, attempt]);

  return (
    <HomeView
      state={state}
      activity={activity}
      cheapest={cheapest}
      onUpload={onUpload}
      onRetry={() => setAttempt((count) => count + 1)}
      onOpenFormat={onOpenFormat}
      onOpenSuppliers={onOpenSuppliers}
      onOpenComparedProduct={onOpenComparedProduct}
      formatHint={formatHint}
    />
  );
}
