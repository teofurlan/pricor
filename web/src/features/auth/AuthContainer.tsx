import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient, type ApiClient, type WorkspaceApiClient } from "../../shared/api/client";
import type { GoogleResolution } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { TERMS_VERSION } from "../../shared/terms";
import { AuthView, type AuthField, type AuthViewState } from "./AuthView";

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

/** `/ingresar#crear-cuenta` opens on account creation instead of sign-in. */
function entryViewFromLocation(): "sign-in" | "sign-up" {
  return typeof window !== "undefined" && window.location.hash === "#crear-cuenta" ? "sign-up" : "sign-in";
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
  const viewRef = useRef<AuthViewState>(view);
  viewRef.current = view;
  const [googleClientId, setGoogleClientId] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [activeEmail, setActiveEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [invalidFields, setInvalidFields] = useState<readonly AuthField[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [resetTokenInvalid, setResetTokenInvalid] = useState(false);
  const [pendingGoogleLink, setPendingGoogleLink] = useState<{ credential: string; email: string } | null>(null);
  const [pendingTermsCredential, setPendingTermsCredential] = useState<string | null>(null);
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [pendingConflict, setPendingConflict] = useState<PendingConflict | null>(null);

  const gisButtonRef = useRef<HTMLDivElement>(null);
  const [gisRendered, setGisRendered] = useState(false);
  const [gisLoadFailed, setGisLoadFailed] = useState(false);
  const [gisReloadNonce, setGisReloadNonce] = useState(0);
  const promptAfterGisLoadRef = useRef(false);
  const gisAttemptRef = useRef(0);
  const onCredentialRef = useRef<((credential: string) => Promise<void>) | null>(null);

  const invalidateGoogleAttempt = useCallback((clearPendingPrompt = false) => {
    gisAttemptRef.current += 1;
    if (clearPendingPrompt) {
      promptAfterGisLoadRef.current = false;
    }
  }, []);

  const acquireBusy = useCallback((): boolean => {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    return true;
  }, []);

  const releaseBusy = useCallback(() => {
    busyRef.current = false;
    setBusy(false);
  }, []);

  const clearErrorState = useCallback(() => {
    setError(null);
    setInvalidFields([]);
  }, []);

  const failField = useCallback((message: string, fields: readonly AuthField[]) => {
    setError(message);
    setInvalidFields(fields);
  }, []);

  const mapApiError = useCallback(
    (err: unknown, fallbackKey: "auth.error.generic" | "auth.error.googleFailed" = "auth.error.generic") => {
      if (err instanceof ApiError) {
        if (err.code === "invalid_credentials") return t("auth.error.invalidCredentials");
        if (err.code === "email_in_use") return t("auth.error.emailInUse");
        if (err.code === "invalid_reset_token") return t("auth.error.invalidResetToken");
        if (err.code === "workspace_already_linked") return t("auth.error.workspaceAlreadyLinked");
        if (err.code === "rate_limited" || err.status === 429) return t("auth.error.rateLimited");
        if (err.code === "email_delivery_failed") return t("auth.error.emailDeliveryFailed");
        if (err.code === "terms_required") return t("terms.consent.outdated");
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
        setView(entryViewFromLocation());
      } catch {
        if (active) setView(initialResetTokenRef.current ? "reset-confirm" : entryViewFromLocation());
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, [api]);

  const handleGoogleCredential = useCallback(
    async (
      credential: string,
      resolution: GoogleResolution = "auto",
      confirmPwd?: string,
      termsVersion?: string,
    ) => {
      if (!api.googleSignIn || !acquireBusy()) return;
      clearErrorState();
      setNotice(null);
      try {
        const reply = await api.googleSignIn(credential, resolution, confirmPwd, termsVersion);
        if (reply.status === "terms_required") {
          if (termsVersion !== undefined) {
            failField(t("terms.consent.outdated"), []);
            return;
          }
          setPendingTermsCredential(credential);
          setActiveEmail(reply.account?.email ?? "");
          setTermsAccepted(false);
          setView("accept-terms");
          return;
        }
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
        const fields: readonly AuthField[] =
          confirmPwd !== undefined && err instanceof ApiError && err.code === "invalid_credentials"
            ? ["password"]
            : [];
        failField(mapApiError(err, "auth.error.googleFailed"), fields);
      } finally {
        releaseBusy();
      }
    },
    [api, acquireBusy, clearErrorState, failField, mapApiError, navigate, releaseBusy, t],
  );

  onCredentialRef.current = (credential) => {
    if (busyRef.current) return Promise.resolve();
    const accepted = view === "sign-up" && termsAccepted;
    return handleGoogleCredential(credential, "auto", undefined, accepted ? TERMS_VERSION : undefined);
  };

  const initGis = useCallback((clientId: string): boolean => {
    const gsi = (window as GoogleWindow).google?.accounts?.id;
    if (!gsi) return false;
    setGisLoadFailed(false);
    const attempt = ++gisAttemptRef.current;
    gsi.initialize({
      client_id: clientId,
      callback: (response) => {
        const onAuthForm = viewRef.current === "sign-in" || viewRef.current === "sign-up";
        if (
          attempt === gisAttemptRef.current &&
          onAuthForm &&
          !busyRef.current &&
          response.credential &&
          onCredentialRef.current
        ) {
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
      invalidateGoogleAttempt(true);
      setGisRendered(false);
      return;
    }
    if (initGis(googleClientId)) {
      if (promptAfterGisLoadRef.current) {
        promptAfterGisLoadRef.current = false;
        (window as GoogleWindow).google?.accounts?.id?.prompt();
      }
      return () => {
        invalidateGoogleAttempt();
      };
    }

    let active = true;
    const onLoad = (event: Event) => {
      const target = event.currentTarget as HTMLScriptElement | null;
      if (target) target.dataset.loaded = "true";
      if (!active) return;
      if (initGis(googleClientId) && promptAfterGisLoadRef.current) {
        promptAfterGisLoadRef.current = false;
        (window as GoogleWindow).google?.accounts?.id?.prompt();
      }
    };
    const onError = (event: Event) => {
      const target = event.currentTarget as HTMLScriptElement | null;
      if (target) {
        target.dataset.failed = "true";
        if (target.parentNode) target.remove();
      }
      if (!active) return;
      setGisRendered(false);
      setGisLoadFailed(true);
      if (promptAfterGisLoadRef.current) {
        promptAfterGisLoadRef.current = false;
        failField(t("auth.error.googleFailed"), []);
      }
    };

    const existing = document.querySelector<HTMLScriptElement>(`script[src="${GSI_SCRIPT_SRC}"]`);
    if (existing && existing.dataset.failed !== "true" && existing.dataset.loaded !== "true") {
      existing.addEventListener("load", onLoad);
      existing.addEventListener("error", onError);
      return () => {
        active = false;
        invalidateGoogleAttempt();
        existing.removeEventListener("load", onLoad);
        existing.removeEventListener("error", onError);
      };
    }
    if (existing) existing.remove();

    const script = document.createElement("script");
    script.src = GSI_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.addEventListener("load", onLoad);
    script.addEventListener("error", onError);
    document.head.appendChild(script);
    return () => {
      active = false;
      invalidateGoogleAttempt();
      script.removeEventListener("load", onLoad);
      script.removeEventListener("error", onError);
      if (script.dataset.loaded !== "true") {
        script.remove();
      }
    };
  }, [view, googleClientId, gisReloadNonce, initGis, invalidateGoogleAttempt, failField, t]);

  function startGoogleSignIn() {
    if (busyRef.current) return;
    const win = window as GoogleWindow;
    if (typeof win.__pricorGooglePrompt === "function") {
      const attempt = ++gisAttemptRef.current;
      win.__pricorGooglePrompt((cred) => {
        const onAuthForm = viewRef.current === "sign-in" || viewRef.current === "sign-up";
        if (
          attempt === gisAttemptRef.current &&
          onAuthForm &&
          !busyRef.current &&
          onCredentialRef.current
        ) {
          void onCredentialRef.current(cred);
        }
      });
      return;
    }
    if (googleClientId && initGis(googleClientId)) {
      win.google?.accounts?.id?.prompt();
      return;
    }
    // GIS failed to load or is not yet ready: remove any failed script element and retry loading.
    const stale = document.querySelector<HTMLScriptElement>(`script[src="${GSI_SCRIPT_SRC}"]`);
    if (gisLoadFailed && stale) stale.remove();
    promptAfterGisLoadRef.current = true;
    if (gisLoadFailed) {
      clearErrorState();
      setGisLoadFailed(false);
      setGisReloadNonce((n) => n + 1);
    } else if (!stale) {
      setGisReloadNonce((n) => n + 1);
    } else {
      failField(t("auth.error.googleFailed"), []);
    }
  }

  function validateEmail(raw: string): boolean {
    const trimmed = raw.trim();
    if (!EMAIL_PATTERN.test(trimmed)) {
      failField(t("auth.error.invalidEmail"), ["email"]);
      return false;
    }
    return true;
  }

  function validateNewPassword(pwd: string): boolean {
    if (pwd.length < 8) {
      failField(t("auth.error.passwordShort"), ["password"]);
      return false;
    }
    if (pwd.length > 128) {
      failField(t("auth.error.passwordLong"), ["password"]);
      return false;
    }
    return true;
  }

  function validateTerms(): boolean {
    if (!termsAccepted) failField(t("terms.consent.required"), ["terms"]);
    return termsAccepted;
  }

  async function submitSignIn() {
    if (!api.signIn || busyRef.current) return;
    clearErrorState();
    setNotice(null);
    if (!validateEmail(email)) return;
    if (!password) {
      failField(t("auth.error.passwordRequired"), ["password"]);
      return;
    }
    if (!acquireBusy()) return;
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
      const fields: readonly AuthField[] =
        err instanceof ApiError && err.code === "invalid_credentials"
          ? ["email", "password"]
          : err instanceof ApiError && err.code === "invalid_input"
            ? ["email"]
            : [];
      failField(mapApiError(err), fields);
    } finally {
      releaseBusy();
    }
  }

  async function submitSignUp() {
    if (!api.signUp || busyRef.current) return;
    clearErrorState();
    setNotice(null);
    if (!validateEmail(email)) return;
    if (!validateNewPassword(password)) return;
    if (!validateTerms()) return;
    if (!acquireBusy()) return;
    try {
      await api.signUp(email.trim(), password, TERMS_VERSION);
      navigate("/app");
    } catch (err) {
      const fields: readonly AuthField[] =
        err instanceof ApiError && (err.code === "email_in_use" || err.code === "invalid_input")
          ? ["email"]
          : [];
      failField(mapApiError(err), fields);
    } finally {
      releaseBusy();
    }
  }

  async function submitResetRequest() {
    if (!api.requestPasswordReset || busyRef.current) return;
    clearErrorState();
    setNotice(null);
    if (!validateEmail(email)) return;
    const normalized = email.trim().toLowerCase();
    if (!acquireBusy()) return;
    try {
      await api.requestPasswordReset(normalized);
      setActiveEmail(normalized);
      setView("reset-sent");
    } catch (err) {
      const fields: readonly AuthField[] =
        err instanceof ApiError && err.code === "invalid_input" ? ["email"] : [];
      failField(mapApiError(err), fields);
    } finally {
      releaseBusy();
    }
  }

  async function submitResetConfirm() {
    if (!api.confirmPasswordReset || !resetToken || busyRef.current) return;
    clearErrorState();
    setResetTokenInvalid(false);
    if (!validateNewPassword(password)) return;
    if (password !== confirmPassword) {
      failField(t("auth.error.passwordMismatch"), ["confirmPassword"]);
      return;
    }
    if (!acquireBusy()) return;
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
      failField(mapApiError(err), []);
    } finally {
      releaseBusy();
    }
  }

  async function submitGoogleLinkPassword() {
    if (!pendingGoogleLink || busyRef.current) return;
    clearErrorState();
    if (!password) {
      failField(t("auth.error.passwordRequired"), ["password"]);
      return;
    }
    await handleGoogleCredential(pendingGoogleLink.credential, "auto", password);
  }

  async function submitGoogleTerms() {
    if (!pendingTermsCredential || busyRef.current) return;
    clearErrorState();
    if (!validateTerms()) return;
    await handleGoogleCredential(pendingTermsCredential, "auto", undefined, TERMS_VERSION);
  }

  async function resolveConflict(resolution: "use_account" | "link_current") {
    if (!pendingConflict || busyRef.current) return;
    if (pendingConflict.kind === "google") {
      await handleGoogleCredential(pendingConflict.credential, resolution, pendingConflict.password);
      return;
    }
    if (!api.signIn || !acquireBusy()) return;
    clearErrorState();
    try {
      await api.signIn(pendingConflict.email, pendingConflict.password, resolution);
      navigate("/app");
    } catch (err) {
      failField(mapApiError(err), []);
    } finally {
      releaseBusy();
    }
  }

  async function handleSignOut() {
    if (!api.signOut || !acquireBusy()) return;
    clearErrorState();
    try {
      await api.signOut();
      setActiveEmail("");
      setPassword("");
      setNotice(t("auth.signedOut.notice"));
      setView("sign-in");
    } catch (err) {
      failField(mapApiError(err), []);
    } finally {
      releaseBusy();
    }
  }

  function backToSignIn() {
    clearErrorState();
    setNotice(null);
    setResetToken(null);
    setResetTokenInvalid(false);
    setPendingGoogleLink(null);
    setPendingTermsCredential(null);
    setTermsAccepted(false);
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
      termsAccepted={termsAccepted}
      googleEnabled={Boolean(googleClientId)}
      gisRendered={gisRendered}
      gisButtonRef={gisButtonRef}
      busy={busy}
      error={error}
      invalidFields={invalidFields}
      notice={notice}
      resetTokenInvalid={resetTokenInvalid}
      onEmailChange={(value) => {
        setEmail(value);
        if (error) clearErrorState();
      }}
      onPasswordChange={(value) => {
        setPassword(value);
        if (error) clearErrorState();
      }}
      onConfirmPasswordChange={(value) => {
        setConfirmPassword(value);
        if (error) clearErrorState();
      }}
      onTermsChange={(value) => {
        setTermsAccepted(value);
        if (error) clearErrorState();
      }}
      onSelectMode={(mode) => {
        clearErrorState();
        setNotice(null);
        setPassword("");
        setTermsAccepted(false);
        setView(mode);
      }}
      onSubmitSignIn={() => void submitSignIn()}
      onSubmitSignUp={() => void submitSignUp()}
      onStartGoogle={startGoogleSignIn}
      onOpenResetRequest={() => {
        invalidateGoogleAttempt(true);
        clearErrorState();
        setNotice(null);
        setResetToken(null);
        setResetTokenInvalid(false);
        setView("reset-request");
      }}
      onSubmitResetRequest={() => void submitResetRequest()}
      onSubmitResetConfirm={() => void submitResetConfirm()}
      onSubmitGoogleLinkPassword={() => void submitGoogleLinkPassword()}
      onSubmitGoogleTerms={() => void submitGoogleTerms()}
      onResolveConflict={(res) => void resolveConflict(res)}
      onCancelFlow={backToSignIn}
      onSignOut={() => void handleSignOut()}
      onBackToSignIn={backToSignIn}
    />
  );
}
