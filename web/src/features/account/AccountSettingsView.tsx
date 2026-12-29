import { useEffect, useRef } from "react";
import type { WorkspaceAccount } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { CsvDelimiterControl } from "../../shared/ui/molecules/CsvDelimiterControl";

interface Props {
  hosted: boolean;
  account: WorkspaceAccount | null;
  unlinking: boolean;
  unlinkFailed: boolean;
  onUnlinkGoogle?: () => void;
}

/** One ruled sheet per subject: who you are, how you like your files. */
export function AccountSettingsView({ hosted, account, unlinking, unlinkFailed, onUnlinkGoogle }: Props) {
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
          {account ? (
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
    </main>
  );
}
