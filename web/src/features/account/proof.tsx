import { useEffect, type RefObject } from "react";
import { ApiError } from "../../shared/api/client";
import { useI18n, type TextKey } from "../../shared/i18n";
import { useGoogleButton } from "../../shared/lib/useGoogleButton";
import { Button } from "../../shared/ui/atoms/Button";

/** What the refusals of every account change mean for the reader. */
export const PROOF_ERRORS: Record<string, TextKey> = {
  invalid_credentials: "delete.error.password",
  google_account_mismatch: "delete.error.google",
  invalid_google_token: "auth.error.googleFailed",
  rate_limited: "auth.error.rateLimited",
  workspace_changed: "delete.error.changed",
  workspace_required: "delete.error.changed",
  confirmation_required: "delete.error.changed",
};

export const errorCode = (failure: unknown) => (failure instanceof ApiError ? failure.code : "");

/**
 * Moves the focus into `panelRef` when it opens and back to what opened it when it closes.
 * `content` is what makes the panel grow after it opened.
 */
export function useBorrowedFocus(panelRef: RefObject<HTMLElement | null>, content?: unknown) {
  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panelRef.current?.focus({ preventScroll: true });
    return () => { if (opener?.isConnected) opener.focus(); };
  }, [panelRef]);
  useEffect(() => {
    // The whole question, not only its first line: the button that answers it may be under the fold.
    panelRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [panelRef, content]);
}

interface PasswordProps {
  label: string;
  autoComplete: "current-password" | "new-password";
  value: string;
  onChange(value: string): void;
  disabled: boolean;
  invalid?: boolean;
  describedBy?: string;
  hint?: string;
}

export function PasswordField({ label, autoComplete, value, onChange, disabled, invalid, describedBy, hint }: PasswordProps) {
  return (
    <label className="account-panel__field">
      {label}
      <input
        type="password"
        autoComplete={autoComplete}
        value={value}
        disabled={disabled}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
      />
      {hint && <span className="account-panel__hint">{hint}</span>}
    </label>
  );
}

interface GoogleProps {
  googleClientId: string | null;
  /** Null until the reader signs in again with Google. */
  credential: string | null;
  onCredential(credential: string): void;
  disabled: boolean;
  children: string;
}

/** Asks for a new Google sign-in, or says that it was already given. */
export function GoogleProof({ googleClientId, credential, onCredential, disabled, children }: GoogleProps) {
  const { t } = useI18n();
  const { gisButtonRef, gisRendered, startGoogleSignIn } = useGoogleButton({
    googleClientId, enabled: credential === null, onCredential,
  });
  if (credential !== null) return <p role="status">{t("delete.googleDone")}</p>;
  return (
    <div className="account-panel__google">
      <p>{children}</p>
      <div ref={gisButtonRef} className="workspace__gis-slot" />
      {!gisRendered && <Button disabled={disabled} onClick={startGoogleSignIn}>{t("workspace.google.signIn")}</Button>}
    </div>
  );
}

/** For password managers: it says whose password the form is about. */
export const AccountName = ({ email }: { email: string }) => (
  <input type="text" name="username" autoComplete="username" value={email} readOnly hidden />
);
