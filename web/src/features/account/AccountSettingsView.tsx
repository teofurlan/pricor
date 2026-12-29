import { useEffect, useRef, type ReactNode } from "react";
import type { WorkspaceAccount } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { CsvDelimiterControl } from "../../shared/ui/molecules/CsvDelimiterControl";

export type AccountState = "loading" | "failed" | "ready";

interface Props {
  /** False when the server keeps one database for everybody and has no accounts. */
  hosted: boolean;
  state: AccountState;
  onRetry(): void;
  account: WorkspaceAccount | null;
  unlinking: boolean;
  unlinkFailed: boolean;
  onUnlinkGoogle?: () => void;
  /** Without it the server cannot delete, and the page does not offer it. */
  onAskDelete?: () => void;
  /** The question about deleting, while it is open. */
  deleteQuestion: ReactNode;
}

/** One ruled sheet per subject: who you are, how you like your files, what Pricor keeps. */
export function AccountSettingsView({ hosted, state, onRetry, account, unlinking, unlinkFailed, onUnlinkGoogle, onAskDelete, deleteQuestion }: Props) {
  const { t } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => { titleRef.current?.focus(); }, []);
  // Until the server says how the account signs in, the page does not guess.
  const methods = account?.sign_in_methods;
  const googleLinked = methods?.includes("google") ?? false;

  return (
    <main className="stage settings">
      <h1 ref={titleRef} tabIndex={-1} className="stage__title">{account ? t("account.profile") : t("settings.title")}</h1>
      {hosted && (
        <section className="settings__group" aria-labelledby="settings-account">
          <h2 id="settings-account">{t("settings.account")}</h2>
          {state === "loading" ? (
            <div className="settings__sheet">
              <div className="settings__row"><p className="settings__text">{t("settings.loading")}</p></div>
            </div>
          ) : state === "failed" ? (
            <div className="settings__sheet">
              <div className="settings__row">
                <p role="alert" className="settings__text">{t("settings.loadError")}</p>
                <Button onClick={onRetry}>{t("delete.retry")}</Button>
              </div>
            </div>
          ) : account ? (
            <div className="settings__sheet">
              <div className="settings__row">
                <p className="settings__name">{t("settings.email")}</p>
                <p className="settings__value">{account.email}</p>
              </div>
              {methods && (
                <>
                  <div className="settings__row">
                    <p className="settings__name">{t("settings.password")}</p>
                    <p className="settings__value">{methods.includes("password") ? t("settings.password.set") : t("settings.password.none")}</p>
                  </div>
                  <div className="settings__row">
                    <p className="settings__name">{t("settings.google")}</p>
                    <p className="settings__value">{googleLinked ? t("settings.google.linked") : t("settings.google.none")}</p>
                    {googleLinked && onUnlinkGoogle && (
                      <Button loading={unlinking} onClick={onUnlinkGoogle}>{t("settings.google.unlink")}</Button>
                    )}
                    {unlinkFailed && <p role="alert" className="settings__error">{t("settings.google.unlinkError")}</p>}
                  </div>
                </>
              )}
            </div>
          ) : (
            <div className="settings__sheet">
              <div className="settings__row">
                <p className="settings__text">{t("settings.anonymous")}</p>
                <a className="app-topbar__signin" href="/ingresar">{t("nudge.signIn")}</a>
              </div>
            </div>
          )}
        </section>
      )}
      <section className="settings__group" aria-labelledby="settings-preferences">
        <h2 id="settings-preferences">{t("settings.preferences")}</h2>
        <div className="settings__sheet">
          <div className="settings__row">
            <p className="settings__text">{t("settings.csv.hint")}</p>
            <CsvDelimiterControl />
          </div>
        </div>
      </section>
      {state === "ready" && onAskDelete && (
        <section className="settings__group" aria-labelledby="settings-data">
          <h2 id="settings-data">{t("settings.data")}</h2>
          <div className="settings__sheet">
            {/* The button stays while the question is open, so the focus has a place to come back to. */}
            <div className="settings__row" hidden={deleteQuestion !== null}>
              <p className="settings__text">{account ? t("settings.data.account") : t("settings.data.work")}</p>
              <Button className="button--danger-quiet" onClick={onAskDelete}>
                {account ? t("delete.account.open") : t("delete.work.open")}
              </Button>
            </div>
            {deleteQuestion}
          </div>
        </section>
      )}
    </main>
  );
}
