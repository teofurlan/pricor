import { useState } from "react";
import { useI18n } from "../../i18n";

export interface SidebarAccountProps {
  email: string;
  collapsed: boolean;
  /** Runs the sign-out; rejects when the server could not end the session. */
  onSignOut(): Promise<void>;
}

/** Who is signed in and the way out, at the bottom of the sidebar. */
export function SidebarAccount({ email, collapsed, onSignOut }: SidebarAccountProps) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const label = busy ? t("account.signingOut") : t("account.signOut");

  async function signOut() {
    setBusy(true);
    setFailed(false);
    try {
      await onSignOut();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sidebar__account">
      <p className="sidebar__email" title={email}>{email}</p>
      <button
        type="button"
        className="sidebar__item"
        disabled={busy}
        aria-label={collapsed ? `${label} (${email})` : undefined}
        title={collapsed ? `${label} (${email})` : undefined}
        onClick={() => void signOut()}
      >
        <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M14 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h8" />
          <path d="M10 12h10m0 0-3.5-3.5M20 12l-3.5 3.5" />
        </svg>
        <span className="sidebar__text">{label}</span>
      </button>
      <p className="sidebar__keeps">{t("account.keeps")}</p>
      {failed && <p role="alert" className="sidebar__error">{t("account.signOutError")}</p>}
    </div>
  );
}
