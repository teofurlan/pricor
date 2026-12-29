import { useId, useRef, useState, type FormEvent } from "react";
import type { WorkspaceApiClient } from "../../shared/api/client";
import type { WorkspaceAccount, WorkspaceInfo } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { AccountName, errorCode, GoogleProof, PasswordField, PROOF_ERRORS, useBorrowedFocus } from "./proof";

const MIN_LENGTH = 8;
const MAX_LENGTH = 128;

const ERRORS: Record<string, TextKey> = {
  ...PROOF_ERRORS,
  email_in_use: "auth.error.emailInUse",
  password_unavailable: "settings.error.unavailable",
  workspace_unavailable: "settings.error.unavailable",
  workspace_busy: "settings.error.unavailable",
};

interface Props {
  api: WorkspaceApiClient;
  /** The workspace the page shows, so a page left open cannot change another account. */
  token: string;
  account: WorkspaceAccount;
  googleClientId: string | null;
  onClose(): void;
  onDone(info: WorkspaceInfo, message: TextKey): void;
}

/** Changes the password, or creates the first one of an account that signs in with Google. */
export function PasswordForm({ api, token, account, googleClientId, onClose, onDone }: Props) {
  const { t } = useI18n();
  const id = useId();
  const panelRef = useRef<HTMLFormElement>(null);
  const [current, setCurrent] = useState("");
  const [credential, setCredential] = useState<string | null>(null);
  const [next, setNext] = useState("");
  const [repeated, setRepeated] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TextKey | null>(null);
  const methods = account.sign_in_methods ?? [];
  const hasPassword = methods.includes("password");
  const withGoogle = methods.includes("google") && googleClientId !== null;
  useBorrowedFocus(panelRef);

  const edit = (set: (value: string) => void) => (value: string) => { set(value); setError(null); };

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (next.length < MIN_LENGTH) return setError("auth.error.passwordShort");
    if (next.length > MAX_LENGTH) return setError("auth.error.passwordLong");
    if (next !== repeated) return setError("auth.error.passwordMismatch");
    setBusy(true);
    setError(null);
    try {
      const info = await api.setPassword!(token, next, credential !== null ? { credential } : { password: current });
      onDone(info, hasPassword ? "settings.password.changed" : "settings.password.created");
    } catch (failure) {
      const code = errorCode(failure);
      setError(ERRORS[code] ?? "settings.error.unknown");
      if (code === "google_account_mismatch" || code === "invalid_google_token") setCredential(null);
      setBusy(false);
    }
  }

  return (
    <form
      ref={panelRef}
      tabIndex={-1}
      className="account-panel"
      aria-label={hasPassword ? t("settings.password.change") : t("settings.password.create")}
      onKeyDown={(event) => { if (event.key === "Escape" && !busy) onClose(); }}
      onSubmit={(event) => void submit(event)}
    >
      <AccountName email={account.email} />
      {hasPassword && credential === null && (
        <PasswordField
          label={t("settings.password.current")} autoComplete="current-password"
          value={current} onChange={edit(setCurrent)} disabled={busy}
          invalid={error === "delete.error.password"} describedBy={error ? `${id}-error` : undefined}
        />
      )}
      {withGoogle && (
        <GoogleProof googleClientId={googleClientId} credential={credential} disabled={busy} onCredential={(value) => { setError(null); setCredential(value); }}>
          {hasPassword ? t("delete.googleOr") : t("delete.google")}
        </GoogleProof>
      )}
      <PasswordField
        label={t("auth.field.newPassword")} autoComplete="new-password" hint={t("auth.field.passwordHint")}
        value={next} onChange={edit(setNext)} disabled={busy}
        invalid={error === "auth.error.passwordShort" || error === "auth.error.passwordLong"} describedBy={error ? `${id}-error` : undefined}
      />
      <PasswordField
        label={t("auth.field.confirmPassword")} autoComplete="new-password"
        value={repeated} onChange={edit(setRepeated)} disabled={busy}
        invalid={error === "auth.error.passwordMismatch"} describedBy={error ? `${id}-error` : undefined}
      />
      {hasPassword && <p>{t("settings.password.sessions")}</p>}
      {error && <p id={`${id}-error`} role="alert" className="error">{t(error)}</p>}
      <div className="actions">
        <Button type="submit" variant="primary" loading={busy} disabled={(current === "" && credential === null) || next === ""}>
          {busy ? t("settings.saving") : t("settings.password.save")}
        </Button>
        <Button disabled={busy} onClick={onClose}>{t("delete.cancel")}</Button>
      </div>
    </form>
  );
}
