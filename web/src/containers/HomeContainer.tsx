import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import type { Activity } from "../api/types";
import { HomeView } from "../components/organisms/HomeView";

/**
 * Loads the recent activity every time Home is shown, so a list approved a moment ago appears
 * when the user comes back. A failure never blocks loading a list.
 */
export function HomeContainer({ api, onUpload }: { api: ApiClient; onUpload(): void }) {
  const [activity, setActivity] = useState<Activity | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    const load = api.activity;
    if (!load) {
      setState("error");
      return;
    }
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
  }, [api]);

  return <HomeView state={state} activity={activity} onUpload={onUpload} />;
}
