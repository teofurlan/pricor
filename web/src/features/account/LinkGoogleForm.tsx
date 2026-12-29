import { useId, useRef, useState, type FormEvent } from "react";
import type { WorkspaceApiClient } from "../../shared/api/client";
import type { WorkspaceAccount, WorkspaceInfo } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { AccountName, errorCode, GoogleProof, PasswordField, PROOF_ERRORS, useBorrowedFocus } from "./proof";

const ERRORS: Record<string, TextKey> = {
  ...PROOF_ERRORS,
  google_email_mismatch: "settings.google.mismatch",
  workspace_unavailable: "settings.error.unavailable",
  workspace_busy: "settings.error.unavailable",
};

interface Props {
  api: WorkspaceApiClient;
  /** The workspace the page shows, so a page left open cannot change another account. */
  token: string;
  account: WorkspaceAccount;
  googleClientId: string;
  onClose(): void;
  onDone(info: WorkspaceInfo, message: TextKey): void;
}

/** Adds Google as a second way into the account. */
export function LinkGoogleForm({ api, token, account, googleClientId, onClose, onDone }: Props) {
  const { t } = useI18n();
  const id = useId();
  const panelRef = useRef<HTMLFormElement>(null);
  const [password, setPassword] = useState("");
  const [credential, setCredential] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TextKey | null>(null);
  useBorrowedFocus(panelRef);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || credential === null || password === "") return;
    setBusy(true);
    setError(null);
    try {
      onDone(await api.linkGoogle!(token, credential, password), "settings.google.linkDone");
    } catch (failure) {
      const code = errorCode(failure);
      setError(ERRORS[code] ?? "settings.error.unknown");
      if (code === "google_email_mismatch" || code === "invalid_google_token") setCredential(null);
      setBusy(false);
    }
  }

  return (
    <form
      ref={panelRef}
      tabIndex={-1}
      className="account-panel"
      aria-label={t("settings.google.link")}
      onKeyDown={(event) => { if (event.key === "Escape" && !busy) onClose(); }}
      onSubmit={(event) => void submit(event)}
    >
      <AccountName email={account.email} />
      <PasswordField
        label={t("settings.password.current")} autoComplete="current-password"
        value={password} onChange={(value) => { setPassword(value); setError(null); }} disabled={busy}
        invalid={error === "delete.error.password"} describedBy={error ? `${id}-error` : undefined}
      />
      <GoogleProof googleClientId={googleClientId} credential={credential} disabled={busy} onCredential={(value) => { setError(null); setCredential(value); }}>
        {t("settings.google.linkBody", { email: account.email })}
      </GoogleProof>
      {error && <p id={`${id}-error`} role="alert" className="error">{t(error, { email: account.email })}</p>}
      <div className="actions">
        <Button type="submit" variant="primary" loading={busy} disabled={credential === null || password === ""}>
          {busy ? t("settings.saving") : t("settings.google.link")}
        </Button>
        <Button disabled={busy} onClick={onClose}>{t("delete.cancel")}</Button>
      </div>
    </form>
  );
}
