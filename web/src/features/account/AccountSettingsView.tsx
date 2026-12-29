import { useEffect, useRef, type ReactNode } from "react";
import type { WorkspaceAccount } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { CsvDelimiterControl } from "../../shared/ui/molecules/CsvDelimiterControl";

export type AccountState = "loading" | "failed" | "ready";
/** The one form open at a time. */
export type AccountForm = "password" | "google" | "delete";

interface Props {
  /** False when the server keeps one database for everybody and has no accounts. */
  hosted: boolean;
  state: AccountState;
  onRetry(): void;
  account: WorkspaceAccount | null;
  form: AccountForm | null;
  /** Opens a form, or closes it when it is the open one. */
  onOpenForm(form: AccountForm): void;
  /** What was just changed. */
  done: TextKey | null;
  canSetPassword: boolean;
  canLinkGoogle: boolean;
  unlinking: boolean;
  unlinkFailed: boolean;
  onUnlinkGoogle?: () => void;
  canDelete: boolean;
  /** The preferences are saved in the account, not only in this browser. */
  keepsPreferences: boolean;
  preferencesFailed: boolean;
  passwordForm: ReactNode;
  googleForm: ReactNode;
  deleteForm: ReactNode;
}

/** One ruled sheet per subject: who you are, how you like your files, what Pricor keeps. */
export function AccountSettingsView(props: Props) {
  const { hosted, state, account, form, onOpenForm, done } = props;
  const { t } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const doneRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => { titleRef.current?.focus(); }, []);
  // The button that was pressed may be gone by now, so the focus goes to the news.
  useEffect(() => { if (done) doneRef.current?.focus(); }, [done]);

  return (
    <main className="stage settings">
      <h1 ref={titleRef} tabIndex={-1} className="stage__title">{account ? t("account.profile") : t("settings.title")}</h1>
      {hosted && (
        <section className="settings__group" aria-labelledby="settings-account">
          <h2 id="settings-account">{t("settings.account")}</h2>
          <div className="settings__sheet">
            {state === "loading" ? (
              <div className="settings__row"><p className="settings__text">{t("settings.loading")}</p></div>
            ) : state === "failed" ? (
              <div className="settings__row">
                <p role="alert" className="settings__text">{t("settings.loadError")}</p>
                <Button onClick={props.onRetry}>{t("delete.retry")}</Button>
              </div>
            ) : account ? (
              <AccountRows {...props} account={account} />
            ) : (
              <div className="settings__row">
                <p className="settings__text">{t("settings.anonymous")}</p>
                <a className="app-topbar__signin" href="/ingresar">{t("nudge.signIn")}</a>
              </div>
            )}
          </div>
          {done && <p ref={doneRef} tabIndex={-1} role="status" className="settings__done">{t(done)}</p>}
        </section>
      )}
      <section className="settings__group" aria-labelledby="settings-preferences">
        <h2 id="settings-preferences">{t("settings.preferences")}</h2>
        <div className="settings__sheet">
          <div className="settings__row">
            <p className="settings__text">
              {t("settings.csv.hint")}{props.keepsPreferences && !props.preferencesFailed && <> {t("settings.csv.account")}</>}
            </p>
            <CsvDelimiterControl />
            {props.preferencesFailed && <p role="alert" className="settings__error">{t("settings.csv.failed")}</p>}
          </div>
        </div>
      </section>
      {state === "ready" && props.canDelete && (
        <section className="settings__group" aria-labelledby="settings-data">
          <h2 id="settings-data">{t("settings.data")}</h2>
          <div className="settings__sheet">
            {/* The button stays while the question is open, so the focus has a place to come back to. */}
            <div className="settings__row" hidden={form === "delete"}>
              <p className="settings__text">{account ? t("settings.data.account") : t("settings.data.work")}</p>
              <Button className="button--danger-quiet" onClick={() => onOpenForm("delete")}>
                {account ? t("delete.account.open") : t("delete.work.open")}
              </Button>
            </div>
            {form === "delete" && props.deleteForm}
          </div>
        </section>
      )}
    </main>
  );
}

/** The email and each way into the account, with what can be done about it. */
function AccountRows(props: Props & { account: WorkspaceAccount }) {
  const { account, form, onOpenForm, onUnlinkGoogle } = props;
  const { t } = useI18n();
  // Until the server says how the account signs in, the page does not guess.
  const methods = account.sign_in_methods;
  const hasPassword = methods?.includes("password") ?? false;
  const hasGoogle = methods?.includes("google") ?? false;
  return (
    <>
      <div className="settings__row">
        <p className="settings__name">{t("auth.field.email")}</p>
        <p className="settings__value">{account.email}</p>
      </div>
      {methods && (
        <>
          <div className="settings__row">
            <p className="settings__name">{t("settings.password")}</p>
            <p className="settings__value">{hasPassword ? t("settings.password.set") : t("settings.password.none")}</p>
            {props.canSetPassword && (
              <Button aria-expanded={form === "password"} onClick={() => onOpenForm("password")}>
                {hasPassword ? t("settings.password.change") : t("settings.password.create")}
              </Button>
            )}
          </div>
          {form === "password" && props.passwordForm}
          <div className="settings__row">
            <p className="settings__name">{t("settings.google")}</p>
            <p className="settings__value">{hasGoogle ? t("settings.google.linked") : t("settings.google.none")}</p>
            {hasGoogle && hasPassword && onUnlinkGoogle && (
              <Button loading={props.unlinking} onClick={onUnlinkGoogle}>{t("settings.google.unlink")}</Button>
            )}
            {!hasGoogle && props.canLinkGoogle && (
              <Button aria-expanded={form === "google"} onClick={() => onOpenForm("google")}>{t("settings.google.link")}</Button>
            )}
            {hasGoogle && !hasPassword && <p className="settings__note">{t("settings.google.onlyWay")}</p>}
            {props.unlinkFailed && <p role="alert" className="settings__error">{t("settings.google.unlinkError")}</p>}
          </div>
          {form === "google" && props.googleForm}
        </>
      )}
    </>
  );
}
