import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, type WorkspaceApiClient } from "../../shared/api/client";
import type { WorkspaceAccount, WorkspaceInfo } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { leaveToLanding } from "../../shared/lib/leaveToLanding";
import { useGoogleButton } from "../../shared/lib/useGoogleButton";
import { tokenOf } from "../../shared/lib/workspaceLink";
import { Button } from "../../shared/ui/atoms/Button";

export type Deleted = "account" | "work";

/** What each refusal means for the reader; anything else leaves the outcome unknown. */
const ERRORS: Record<string, TextKey> = {
  invalid_credentials: "delete.error.password",
  google_account_mismatch: "delete.error.google",
  invalid_google_token: "auth.error.googleFailed",
  rate_limited: "auth.error.rateLimited",
  workspace_changed: "delete.error.changed",
  workspace_required: "delete.error.changed",
  confirmation_required: "delete.error.changed",
  delete_unavailable: "delete.error.unavailable",
  workspace_unavailable: "delete.error.unavailable",
  workspace_busy: "delete.error.unavailable",
  delete_incomplete: "delete.error.incomplete",
};

interface Props {
  api: WorkspaceApiClient;
  /** The workspace on screen: only that one can be deleted from here. */
  token: string;
  googleClientId: string | null;
  /** The account the page shows, until the server says which one it is now. */
  shownAccount: WorkspaceAccount | null;
  onClose(): void;
  onDeleted(what: Deleted): void;
}

/**
 * The question before deleting the workspace, and its account when it has one. It asks the server
 * what this browser uses now, because another tab may have signed in or opened another workspace
 * since the page loaded.
 */
export function DeleteWorkspace({ api, token, googleClientId, shownAccount, onClose, onDeleted }: Props) {
  const { t } = useI18n();
  const id = useId();
  const panelRef = useRef<HTMLElement>(null);
  const [current, setCurrent] = useState<WorkspaceInfo | null>(null);
  const [password, setPassword] = useState("");
  const [credential, setCredential] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TextKey | null>(null);
  const incomplete = error === "delete.error.incomplete";

  useEffect(() => {
    let active = true;
    api.currentWorkspace()
      .then((info) => { if (active) { if (info && tokenOf(info.link) === token) setCurrent(info); else setError("delete.error.changed"); } })
      .catch(() => { if (active) setError("delete.error.load"); });
    return () => { active = false; };
  }, [api, token]);

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panelRef.current?.focus();
    return () => { if (opener?.isConnected) opener.focus(); };
  }, []);

  const account = (current ? current.account : shownAccount) ?? null;
  const methods = account?.sign_in_methods ?? [];
  const withPassword = methods.includes("password");
  const withGoogle = methods.includes("google") && googleClientId !== null;
  // Without knowing what this browser uses there is nothing to confirm.
  const asking = !incomplete && (current !== null || error === null);
  const confirmed = account === null || password !== "" || credential !== null;
  const { gisButtonRef, gisRendered, startGoogleSignIn } = useGoogleButton({
    googleClientId,
    enabled: withGoogle && credential === null && asking,
    onCredential: (value) => { setError(null); setCredential(value); },
  });

  function close() {
    if (busy) return;
    // The workspace is already gone: the page behind this question has nothing left to show.
    if (incomplete) leaveToLanding();
    else onClose();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!current || busy || !confirmed) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteWorkspace!(token, credential !== null ? { credential } : password ? { password } : {});
      onDeleted(account ? "account" : "work");
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.code : "";
      setError(ERRORS[code] ?? "delete.error.unknown");
      if (code === "google_account_mismatch" || code === "invalid_google_token") setCredential(null);
      setBusy(false);
    }
  }

  return (
    <section
      ref={panelRef}
      tabIndex={-1}
      className="delete-panel"
      role="alertdialog"
      aria-labelledby={`${id}-title`}
      aria-describedby={current ? `${id}-body` : undefined}
      onKeyDown={(event) => { if (event.key === "Escape") close(); }}
    >
      <h2 id={`${id}-title`} className="delete-panel__title">
        {account ? t("delete.account.title", { email: account.email }) : t("delete.work.title")}
      </h2>
      {!current && !error && <p>{t("delete.loading")}</p>}
      {current && !incomplete && (
        <div id={`${id}-body`} className="delete-panel__form">
          <p>{account ? t("delete.account.body") : t("delete.work.body")}</p>
          <p><strong>{t("delete.final")}</strong></p>
        </div>
      )}
      <form className="delete-panel__form" onSubmit={(event) => void submit(event)}>
        {asking && withPassword && credential === null && (
          <>
            {/* For password managers: it says whose password this is. */}
            <input type="text" name="username" autoComplete="username" value={account?.email ?? ""} readOnly hidden />
            <label className="delete-panel__field">
              {t("delete.password")}
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                disabled={busy}
                aria-invalid={error === "delete.error.password" || undefined}
                aria-describedby={error ? `${id}-error` : undefined}
                onChange={(event) => { setPassword(event.target.value); setError(null); }}
              />
            </label>
          </>
        )}
        {asking && withGoogle && (
          credential !== null ? <p role="status">{t("delete.googleDone")}</p> : (
            <div className="delete-panel__google">
              <p>{withPassword ? t("delete.googleOr") : t("delete.google")}</p>
              <div ref={gisButtonRef} className="workspace__gis-slot" />
              {!gisRendered && (
                <Button disabled={busy} onClick={startGoogleSignIn}>{t("workspace.google.signIn")}</Button>
              )}
            </div>
          )
        )}
        {error && <p id={`${id}-error`} role="alert" className="error">{t(error)}</p>}
        <div className="actions">
          {current && (
            <Button type="submit" className="button--danger" loading={busy} disabled={!confirmed}>
              {busy ? t("delete.submitting")
                : incomplete ? t("delete.retry")
                : account ? t("delete.account.submit") : t("delete.work.submit")}
            </Button>
          )}
          <Button disabled={busy} onClick={close}>{incomplete ? t("delete.done.home") : t("delete.cancel")}</Button>
        </div>
      </form>
    </section>
  );
}

/** What is left on screen once everything was deleted. */
export function DeletedNotice({ what }: { what: Deleted }) {
  const { t } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => { titleRef.current?.focus(); }, []);
  return (
    <main className="deleted-notice">
      <h1 ref={titleRef} tabIndex={-1} className="stage__title">
        {what === "account" ? t("delete.account.done") : t("delete.work.done")}
      </h1>
      <p>{t("delete.done.body")}</p>
      <Button variant="primary" onClick={leaveToLanding}>{t("delete.done.home")}</Button>
    </main>
  );
}
