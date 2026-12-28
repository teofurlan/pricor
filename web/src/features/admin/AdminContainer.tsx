import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient, type ApiClient, type UsageApiClient } from "../../shared/api/client";
import { AdminView, type AdminState } from "./AdminView";

const GSI_SCRIPT_SRC = "https://accounts.google.com/gsi/client";

interface GoogleIdentityApi {
  initialize(options: { client_id: string; callback: (response: { credential?: string }) => void }): void;
  renderButton(parent: HTMLElement, options: Record<string, unknown>): void;
}

const google = () => (window as { google?: { accounts?: { id?: GoogleIdentityApi } } }).google?.accounts?.id;

export interface AdminContainerProps {
  api?: Pick<ApiClient, "config"> & UsageApiClient;
}

/** The Google ID token lives in memory only: reloading the page asks to sign in again. */
export function AdminContainer({ api: providedApi }: AdminContainerProps) {
  const api = useMemo(() => providedApi ?? createApiClient(), [providedApi]);
  const [state, setState] = useState<AdminState>({ kind: "loading" });
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const credential = useRef<string | null>(null);
  // Only the latest request may change the page; signing out makes any pending one stale.
  const latest = useRef(0);
  const button = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    if (!credential.current) return;
    const request = ++latest.current;
    setBusy(true);
    try {
      const { days } = await api.usage(credential.current);
      if (request !== latest.current) return;
      setState({ kind: "ready", days });
    } catch (error) {
      if (request !== latest.current) return;
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) setState({ kind: "signed-out", expired: true });
      else if (status === 403) setState({ kind: "forbidden" });
      else if (status === 404) setState({ kind: "off" });
      else setState({ kind: "failed" });
    } finally {
      if (request === latest.current) setBusy(false);
    }
  }, [api]);

  useEffect(() => {
    let active = true;
    let script: HTMLScriptElement | null = null;
    let start: (() => void) | null = null;
    const fail = () => active && setState({ kind: "failed" });

    setState({ kind: "loading" });
    api.config().then((config) => {
      const clientId = config.google_client_id;
      if (!active) return;
      if (!clientId) return setState({ kind: "off" });
      start = () => {
        const gsi = google();
        if (!active || !button.current) return;
        if (!gsi) return fail();
        gsi.initialize({
          client_id: clientId,
          callback: (response) => {
            if (!active || !response.credential) return;
            credential.current = response.credential;
            setState({ kind: "loading" });
            void load();
          },
        });
        button.current.replaceChildren();
        gsi.renderButton(button.current, { theme: "outline", size: "large" });
        setState({ kind: "signed-out" });
      };
      if (google()) return start();
      script = document.createElement("script");
      script.src = GSI_SCRIPT_SRC;
      script.async = true;
      script.addEventListener("load", start);
      script.addEventListener("error", fail);
      document.head.appendChild(script);
    }, fail);

    return () => {
      active = false;
      script?.remove();
    };
  }, [api, attempt, load]);

  return (
    <AdminView
      state={state}
      now={new Date()}
      busy={busy}
      googleButton={button}
      onRetry={() => (credential.current ? void load() : setAttempt((n) => n + 1))}
      onRefresh={() => void load()}
      onSignOut={() => {
        credential.current = null;
        latest.current += 1;
        setBusy(false);
        setState({ kind: "signed-out" });
      }}
    />
  );
}
