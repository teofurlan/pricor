import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient, type ApiClient, type WorkspaceApiClient } from "../../api/client";
import type { GoogleResolution } from "../../api/types";
import { useI18n } from "../../i18n";
import { AuthView, type AuthViewState } from "./AuthView";

const GSI_SCRIPT_SRC = "https://accounts.google.com/gsi/client";
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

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
  __pricorGooglePrompt?: (onCredential: (credential: string) => void) => void;
}

type PendingConflict =
  | { kind: "password"; email: string; password: string }
  | { kind: "google"; credential: string; email: string; password?: string };

export interface AuthContainerProps {
  api?: Pick<ApiClient, "config"> & WorkspaceApiClient;
  initialResetToken?: string | null;
  onNavigate?(path: string): void;
}

function parseResetTokenFromLocation(): string | null {
  if (typeof window === "undefined") return null;
  const rawHash = window.location.hash.replace(/^#/, "");
  if (rawHash) {
    const hashParams = new URLSearchParams(rawHash);
    const fromHash = hashParams.get("reset")?.trim() ?? "";
    if (fromHash) return fromHash;
  }
  const searchParams = new URLSearchParams(window.location.search);
  const fromQuery = searchParams.get("reset")?.trim() ?? "";
  return fromQuery || null;
}

function scrubResetTokenFromLocation(): void {
  if (typeof window === "undefined") return;
  const searchParams = new URLSearchParams(window.location.search);
  const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const hadQuery = searchParams.has("reset");
  const hadHash = hashParams.has("reset");
  if (!hadQuery && !hadHash) return;
  searchParams.delete("reset");
  hashParams.delete("reset");
  const cleanSearch = searchParams.toString();
  const cleanHash = hashParams.toString();
  const cleanUrl = `${window.location.pathname}${cleanSearch ? `?${cleanSearch}` : ""}${cleanHash ? `#${cleanHash}` : ""}`;
  try {
    window.history.replaceState(null, "", cleanUrl);
  } catch {
    // ignore history errors in constrained sandboxes
  }
}

function defaultNavigate(path: string): void {
  window.location.assign(path);
}

/** Container owning API calls, Google Identity Services lifecycle, and auth state transitions. */
export function AuthContainer({ api: providedApi, initialResetToken, onNavigate }: AuthContainerProps) {
  const { t } = useI18n();
  const api = useMemo(() => providedApi ?? createApiClient(), [providedApi]);
  const navigate = onNavigate ?? defaultNavigate;

  const [resetToken, setResetToken] = useState<string | null>(() =>
    initialResetToken !== undefined ? initialResetToken : parseResetTokenFromLocation(),
  );
  const initialResetTokenRef = useRef<string | null>(resetToken);
  const [view, setView] = useState<AuthViewState>("loading");
  const [googleClientId, setGoogleClientId] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [activeEmail, setActiveEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [resetTokenInvalid, setResetTokenInvalid] = useState(false);
  const [pendingGoogleLink, setPendingGoogleLink] = useState<{ credential: string; email: string } | null>(null);
  const [pendingConflict, setPendingConflict] = useState<PendingConflict | null>(null);

  const gisButtonRef = useRef<HTMLDivElement>(null);
  const [gisRendered, setGisRendered] = useState(false);
  const onCredentialRef = useRef<((credential: string) => Promise<void>) | null>(null);

  const mapApiError = useCallback(
    (err: unknown, fallbackKey: "auth.error.generic" | "auth.error.googleFailed" = "auth.error.generic") => {
      if (err instanceof ApiError) {
        if (err.code === "invalid_credentials") return t("auth.error.invalidCredentials");
        if (err.code === "email_in_use") return t("auth.error.emailInUse");
        if (err.code === "invalid_reset_token") return t("auth.error.invalidResetToken");
        if (err.code === "workspace_already_linked") return t("auth.error.workspaceAlreadyLinked");
        if (err.code === "rate_limited" || err.status === 429) return t("auth.error.rateLimited");
        if (err.code === "email_delivery_failed") return t("auth.error.emailDeliveryFailed");
        if (err.code === "invalid_input") return t("auth.error.invalidEmail");
      }
      return t(fallbackKey);
    },
    [t],
  );

  useEffect(() => {
    if (initialResetToken === undefined && initialResetTokenRef.current) {
      scrubResetTokenFromLocation();
    }
  }, [initialResetToken]);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      try {
        const cfg = api.config ? await api.config() : null;
        if (!active) return;
        if (!cfg?.workspaces) {
          setView("local");
          return;
        }
        setGoogleClientId(cfg.google_client_id ?? null);
        if (initialResetTokenRef.current) {
          setView("reset-confirm");
          return;
        }
        const current = await api.currentWorkspace().catch(() => null);
        if (!active) return;
        if (current?.account?.email) {
          setActiveEmail(current.account.email);
          setView("signed-in");
          return;
        }
        setView("sign-in");
      } catch {
        if (active) setView(initialResetTokenRef.current ? "reset-confirm" : "sign-in");
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, [api]);

  const handleGoogleCredential = useCallback(
    async (credential: string, resolution: GoogleResolution = "auto", confirmPwd?: string) => {
      if (!api.googleSignIn) return;
      setBusy(true);
      setError(null);
      setNotice(null);
      try {
        const reply = await api.googleSignIn(credential, resolution, confirmPwd);
        if (reply.status === "password_required") {
          const targetEmail = reply.account?.email ?? "";
          setPendingGoogleLink({ credential, email: targetEmail });
          setActiveEmail(targetEmail);
          setPassword("");
          setView("link-google-password");
          return;
        }
        if (reply.status === "conflict") {
          const targetEmail = reply.account?.email ?? "";
          setPendingConflict({ kind: "google", credential, email: targetEmail, password: confirmPwd });
          setActiveEmail(targetEmail);
          setView("conflict");
          return;
        }
        navigate("/app");
      } catch (err) {
        setError(mapApiError(err, "auth.error.googleFailed"));
      } finally {
        setBusy(false);
      }
    },
    [api, mapApiError, navigate],
  );

  onCredentialRef.current = (credential) => handleGoogleCredential(credential, "auto");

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
      const measured = Math.floor(gisButtonRef.current.getBoundingClientRect().width);
      const width = measured > 0 ? Math.min(400, Math.max(220, measured)) : 300;
      gisButtonRef.current.innerHTML = "";
      gsi.renderButton(gisButtonRef.current, { theme: "outline", size: "large", width });
      setGisRendered(true);
    }
    return true;
  }, []);

  useEffect(() => {
    const showGoogle = (view === "sign-in" || view === "sign-up") && Boolean(googleClientId);
    if (!showGoogle || !googleClientId) {
      setGisRendered(false);
      return;
    }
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
  }, [view, googleClientId, initGis]);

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

  function validateEmail(raw: string): boolean {
    const trimmed = raw.trim();
    if (!EMAIL_PATTERN.test(trimmed)) {
      setError(t("auth.error.invalidEmail"));
      return false;
    }
    return true;
  }

  function validateNewPassword(pwd: string): boolean {
    if (pwd.length < 8) {
      setError(t("auth.error.passwordShort"));
      return false;
    }
    if (pwd.length > 128) {
      setError(t("auth.error.passwordLong"));
      return false;
    }
    return true;
  }

  async function submitSignIn() {
    if (!api.signIn) return;
    setError(null);
    setNotice(null);
    if (!validateEmail(email)) return;
    if (!password) {
      setError(t("auth.error.passwordRequired"));
      return;
    }
    setBusy(true);
    try {
      const reply = await api.signIn(email.trim(), password, "auto");
      if (reply.status === "conflict") {
        setPendingConflict({ kind: "password", email: reply.account.email, password });
        setActiveEmail(reply.account.email);
        setView("conflict");
        return;
      }
      navigate("/app");
    } catch (err) {
      setError(mapApiError(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitSignUp() {
    if (!api.signUp) return;
    setError(null);
    setNotice(null);
    if (!validateEmail(email)) return;
    if (!validateNewPassword(password)) return;
    setBusy(true);
    try {
      await api.signUp(email.trim(), password);
      navigate("/app");
    } catch (err) {
      setError(mapApiError(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitResetRequest() {
    if (!api.requestPasswordReset) return;
    setError(null);
    setNotice(null);
    if (!validateEmail(email)) return;
    const normalized = email.trim().toLowerCase();
    setBusy(true);
    try {
      await api.requestPasswordReset(normalized);
      setActiveEmail(normalized);
      setView("reset-sent");
    } catch (err) {
      setError(mapApiError(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitResetConfirm() {
    if (!api.confirmPasswordReset || !resetToken) return;
    setError(null);
    setResetTokenInvalid(false);
    if (!validateNewPassword(password)) return;
    if (password !== confirmPassword) {
      setError(t("auth.error.passwordMismatch"));
      return;
    }
    setBusy(true);
    try {
      await api.confirmPasswordReset(resetToken, password);
      setResetToken(null);
      setPassword("");
      setConfirmPassword("");
      setView("reset-done");
    } catch (err) {
      if (err instanceof ApiError && err.code === "invalid_reset_token") {
        setResetTokenInvalid(true);
      }
      setError(mapApiError(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitGoogleLinkPassword() {
    if (!pendingGoogleLink) return;
    setError(null);
    if (!password) {
      setError(t("auth.error.passwordRequired"));
      return;
    }
    await handleGoogleCredential(pendingGoogleLink.credential, "auto", password);
  }

  async function resolveConflict(resolution: "use_account" | "link_current") {
    if (!pendingConflict) return;
    if (pendingConflict.kind === "google") {
      await handleGoogleCredential(pendingConflict.credential, resolution, pendingConflict.password);
      return;
    }
    if (!api.signIn) return;
    setBusy(true);
    setError(null);
    try {
      await api.signIn(pendingConflict.email, pendingConflict.password, resolution);
      navigate("/app");
    } catch (err) {
      setError(mapApiError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut() {
    if (!api.signOut) return;
    setBusy(true);
    setError(null);
    try {
      await api.signOut();
      setActiveEmail("");
      setPassword("");
      setNotice(t("auth.signedOut.notice"));
      setView("sign-in");
    } catch (err) {
      setError(mapApiError(err));
    } finally {
      setBusy(false);
    }
  }

  function backToSignIn() {
    setError(null);
    setNotice(null);
    setResetToken(null);
    setResetTokenInvalid(false);
    setPendingGoogleLink(null);
    setPendingConflict(null);
    setPassword("");
    setConfirmPassword("");
    setView("sign-in");
  }

  return (
    <AuthView
      view={view}
      email={email}
      password={password}
      confirmPassword={confirmPassword}
      activeEmail={activeEmail}
      googleEnabled={Boolean(googleClientId)}
      gisRendered={gisRendered}
      gisButtonRef={gisButtonRef}
      busy={busy}
      error={error}
      notice={notice}
      resetTokenInvalid={resetTokenInvalid}
      onEmailChange={(value) => {
        setEmail(value);
        if (error) setError(null);
      }}
      onPasswordChange={(value) => {
        setPassword(value);
        if (error) setError(null);
      }}
      onConfirmPasswordChange={(value) => {
        setConfirmPassword(value);
        if (error) setError(null);
      }}
      onSelectMode={(mode) => {
        setError(null);
        setNotice(null);
        setPassword("");
        setView(mode);
      }}
      onSubmitSignIn={() => void submitSignIn()}
      onSubmitSignUp={() => void submitSignUp()}
      onStartGoogle={startGoogleSignIn}
      onOpenResetRequest={() => {
        setError(null);
        setNotice(null);
        setResetToken(null);
        setResetTokenInvalid(false);
        setView("reset-request");
      }}
      onSubmitResetRequest={() => void submitResetRequest()}
      onSubmitResetConfirm={() => void submitResetConfirm()}
      onSubmitGoogleLinkPassword={() => void submitGoogleLinkPassword()}
      onResolveConflict={(res) => void resolveConflict(res)}
      onCancelFlow={backToSignIn}
      onSignOut={() => void handleSignOut()}
      onBackToSignIn={backToSignIn}
    />
  );
}
