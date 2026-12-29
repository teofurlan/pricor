import { useCallback, useEffect, useRef, useState } from "react";

const GSI_SCRIPT_SRC = "https://accounts.google.com/gsi/client";

interface GoogleIdentityApi {
  initialize(options: {
    client_id: string;
    callback: (response: { credential?: string }) => void;
  }): void;
  prompt(): void;
  renderButton?(parent: HTMLElement, options: Record<string, unknown>): void;
}

interface GoogleWindow extends Window {
  google?: { accounts?: { id?: GoogleIdentityApi } };
  __pricorGooglePrompt?: (cb: (credential: string) => void) => void;
}

interface Args {
  googleClientId: string | null;
  /** Whether the button is on screen now. */
  enabled: boolean;
  onCredential?: (credential: string) => void | Promise<void>;
}

/**
 * Google's own sign-in button, drawn inside `gisButtonRef`. While `gisRendered` is false the caller
 * shows a button of its own that calls `startGoogleSignIn`.
 */
export function useGoogleButton({ googleClientId, enabled, onCredential }: Args) {
  const [gisRendered, setGisRendered] = useState(false);
  const gisButtonRef = useRef<HTMLDivElement>(null);
  const onCredentialRef = useRef(onCredential);
  onCredentialRef.current = onCredential;

  const initGis = useCallback((clientId: string): boolean => {
    const gsi = (window as GoogleWindow).google?.accounts?.id;
    if (!gsi) return false;
    gsi.initialize({
      client_id: clientId,
      callback: (response) => {
        if (response.credential && onCredentialRef.current) {
          void onCredentialRef.current(response.credential);
        }
      },
    });
    if (gisButtonRef.current && typeof gsi.renderButton === "function") {
      gisButtonRef.current.innerHTML = "";
      gsi.renderButton(gisButtonRef.current, { theme: "outline", size: "medium" });
      setGisRendered(true);
    }
    return true;
  }, []);

  useEffect(() => {
    if (!enabled) {
      setGisRendered(false);
      return;
    }
    if (!googleClientId) return;
    if (initGis(googleClientId)) return;

    let active = true;
    const onLoad = () => {
      if (active) initGis(googleClientId);
    };

    const existing = document.querySelector<HTMLScriptElement>(`script[src="${GSI_SCRIPT_SRC}"]`);
    if (existing) {
      existing.addEventListener("load", onLoad);
      return () => {
        active = false;
        existing.removeEventListener("load", onLoad);
      };
    }

    const script = document.createElement("script");
    script.src = GSI_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.addEventListener("load", onLoad);
    script.addEventListener("error", () => undefined);
    document.head.appendChild(script);
    return () => {
      active = false;
      script.removeEventListener("load", onLoad);
    };
  }, [googleClientId, enabled, initGis]);

  function startGoogleSignIn() {
    const win = window as GoogleWindow;
    if (typeof win.__pricorGooglePrompt === "function") {
      win.__pricorGooglePrompt((cred) => {
        if (onCredentialRef.current) void onCredentialRef.current(cred);
      });
      return;
    }
    if (googleClientId && initGis(googleClientId)) {
      win.google?.accounts?.id?.prompt();
    }
  }

  return { gisButtonRef, gisRendered, startGoogleSignIn };
}
