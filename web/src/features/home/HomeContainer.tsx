import { useEffect, useState } from "react";
import type { ApiClient } from "../../shared/api/client";
import type { Activity } from "../../shared/api/types";
import { HomeView } from "./HomeView";

export interface HomeContainerProps {
  api: ApiClient;
  /** False until the hosted workspace exists; requests before that are refused. */
  dataReady: boolean;
  onUpload(): void;
  onOpenFormat?: () => void;
  onOpenSuppliers?: () => void;
  formatHint?: string;
}

/**
 * Loads the recent activity every time Home is shown, so a list approved a moment ago appears
 * when the user comes back. A failure never blocks loading a list.
 */
export function HomeContainer({ api, dataReady, onUpload, onOpenFormat, onOpenSuppliers, formatHint }: HomeContainerProps) {
  const [activity, setActivity] = useState<Activity | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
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

  return (
    <HomeView
      state={state}
      activity={activity}
      onUpload={onUpload}
      onRetry={() => setAttempt((count) => count + 1)}
      onOpenFormat={onOpenFormat}
      onOpenSuppliers={onOpenSuppliers}
      formatHint={formatHint}
    />
  );
}
