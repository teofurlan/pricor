import { useEffect, useId, useRef, useState } from "react";
import { useI18n } from "../../i18n";
import { onDismiss } from "../../lib/dismiss";

export interface SidebarAccountProps {
  /** Null for a visitor without an account, who only gets the settings. */
  email: string | null;
  collapsed: boolean;
  /** Whether the settings page is the one on screen. */
  current: boolean;
  onOpenSettings(): void;
  /** Runs the sign-out; rejects when the server could not end the session. */
  onSignOut(): Promise<void>;
}

/** The way into the settings at the bottom of the sidebar; with an account, a menu that also signs out. */
export function SidebarAccount({ email, collapsed, current, onOpenSettings, onSignOut }: SidebarAccountProps) {
  const { t } = useI18n();
  const menuId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const keyRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!open || !rootRef.current) return;
    return onDismiss(rootRef.current, (byKey) => {
      setOpen(false);
      if (byKey) keyRef.current?.focus();
    });
  }, [open]);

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

  if (email === null) {
    return (
      <div className="sidebar__account">
        <button
          type="button"
          className="sidebar__item"
          aria-current={current ? "page" : undefined}
          aria-label={collapsed ? t("settings.title") : undefined}
          title={collapsed ? t("settings.title") : undefined}
          onClick={onOpenSettings}
        >
          <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 7h9M19 7h1M4 17h1M11 17h9" />
            <circle cx="16" cy="7" r="2.5" />
            <circle cx="8" cy="17" r="2.5" />
          </svg>
          <span className="sidebar__text">{t("settings.title")}</span>
        </button>
      </div>
    );
  }

  return (
    <div className="sidebar__account" ref={rootRef}>
      <button
        ref={keyRef}
        type="button"
        className={`sidebar__item${current ? " sidebar__item--active" : ""}`}
        aria-expanded={open}
        aria-controls={menuId}
        aria-label={t("account.key", { email })}
        title={email}
        onClick={() => { setFailed(false); setOpen(!open); }}
      >
        <span className="account-initial" aria-hidden="true">{email.charAt(0).toUpperCase()}</span>
        <span className="sidebar__text"><span className="sidebar__email">{email}</span></span>
      </button>
      {open && (
        <div id={menuId} className="account-menu account-menu--sidebar">
          <p className="account-menu__email">{email}</p>
          <button
            type="button"
            className="account-menu__item"
            aria-current={current ? "page" : undefined}
            onClick={() => { setOpen(false); onOpenSettings(); }}
          >
            {t("account.profile")}
          </button>
          <button type="button" className="account-menu__item" disabled={busy} onClick={() => void signOut()}>
            {busy ? t("account.signingOut") : t("account.signOut")}
          </button>
          <p className="account-menu__note">{t("account.keeps")}</p>
          {failed && <p role="alert" className="account-menu__error">{t("account.signOutError")}</p>}
        </div>
      )}
    </div>
  );
}
