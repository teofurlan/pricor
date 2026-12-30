import type { ReactNode } from "react";
import { useI18n } from "../../i18n";
import { Logo } from "../atoms/Logo";

/** The places a user can be in the shell. "home" is slotted in once the Home view exists. */
export type ShellView = "home" | "upload" | "suppliers" | "comparison" | "format" | "settings";

export interface SidebarProps {
  view: ShellView;
  onNavigate(view: ShellView): void;
  /** When omitted, the item is not shown: only working destinations appear. */
  showSuppliers?: boolean;
  /** When omitted, the item is not shown: only working destinations appear. */
  showComparison?: boolean;
  /** When omitted, the item is not shown: only working destinations appear. */
  showFormat?: boolean;
  formatHint?: string;
  onOpenNotes?: () => void;
  notesCount?: number;
  onOpenAssistant?: () => void;
  assistantOpen?: boolean;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  /** The account menu or the way into the settings, pinned to the bottom of the bar. */
  account?: ReactNode;
}

function IconHome() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3 10.5 12 3l9 7.5" />
      <path d="M5.5 9.5V20h13V9.5" />
    </svg>
  );
}

function IconUpload() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 16V4m0 0-4.5 4.5M12 4l4.5 4.5" />
      <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
    </svg>
  );
}

function IconFormat() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M9 4v16M15 4v16M3 10h18" />
    </svg>
  );
}

function IconSuppliers() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3 9h18v11H3z" />
      <path d="M3 9 5.5 4h13L21 9" />
      <path d="M9 20v-6h6v6" />
    </svg>
  );
}

function IconComparison() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 4v16M8 20h8M5 6.5h14" />
      <path d="M5 6.5 2.5 13h5L5 6.5ZM19 6.5 16.5 13h5L19 6.5Z" />
    </svg>
  );
}

function IconNotes() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M6 3h9l5 5v13H6z" />
      <path d="M15 3v5h5M9 12h6M9 16h4" />
    </svg>
  );
}

function IconAssistant() {
  return (
    <svg className="sidebar__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9l-5 4V6Z" />
      <path d="M8 9.5h8M8 13h5" />
    </svg>
  );
}

function IconToggle({ collapsed }: { collapsed: boolean }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M9 4v16" />
      {collapsed ? <path d="m13 9 3 3-3 3" /> : <path d="m16 9-3 3 3 3" />}
    </svg>
  );
}

export function Sidebar({
  view,
  onNavigate,
  showSuppliers = false,
  showComparison = false,
  showFormat = false,
  formatHint,
  onOpenNotes,
  notesCount = 0,
  onOpenAssistant,
  assistantOpen = false,
  collapsed = false,
  onToggleCollapse,
  account,
}: SidebarProps) {
  const { t } = useI18n();
  const toggleLabel = collapsed ? t("nav.expand") : t("nav.collapse");
  const formatLabel = formatHint ? `${t("nav.format")} ${formatHint}` : t("nav.format");
  const notesLabel = notesCount > 0 ? `${t("nav.notes")} ${t("nav.notesCount", { count: notesCount })}` : t("nav.notes");

  return (
    <nav className={`sidebar${collapsed ? " sidebar--collapsed" : ""}`} aria-label={t("nav.label")}>
      <div className="sidebar__head">
        <div className="sidebar__brand">
          <Logo />
        </div>
        {onToggleCollapse && (
          <button
            type="button"
            className="sidebar__toggle"
            aria-expanded={!collapsed}
            aria-label={toggleLabel}
            title={toggleLabel}
            onClick={onToggleCollapse}
          >
            <IconToggle collapsed={collapsed} />
          </button>
        )}
      </div>
      <ul className="sidebar__nav">
        <li>
          <button
            type="button"
            className="sidebar__item"
            aria-current={view === "home" ? "page" : undefined}
            aria-label={collapsed ? t("nav.home") : undefined}
            title={collapsed ? t("nav.home") : undefined}
            onClick={() => onNavigate("home")}
          >
            <IconHome />
            <span className="sidebar__text">{t("nav.home")}</span>
          </button>
        </li>
        <li>
          <button
            type="button"
            className="sidebar__item"
            aria-current={view === "upload" ? "page" : undefined}
            aria-label={collapsed ? t("nav.upload") : undefined}
            title={collapsed ? t("nav.upload") : undefined}
            onClick={() => onNavigate("upload")}
          >
            <IconUpload />
            <span className="sidebar__text">{t("nav.upload")}</span>
          </button>
        </li>
        {showSuppliers && (
          <li>
            <button
              type="button"
              className="sidebar__item"
              aria-current={view === "suppliers" ? "page" : undefined}
              aria-label={collapsed ? t("nav.suppliers") : undefined}
              title={collapsed ? t("nav.suppliers") : undefined}
              onClick={() => onNavigate("suppliers")}
            >
              <IconSuppliers />
              <span className="sidebar__text">{t("nav.suppliers")}</span>
            </button>
          </li>
        )}
        {showComparison && (
          <li>
            <button
              type="button"
              className="sidebar__item"
              aria-current={view === "comparison" ? "page" : undefined}
              aria-label={collapsed ? t("nav.comparison") : undefined}
              title={collapsed ? t("nav.comparison") : undefined}
              onClick={() => onNavigate("comparison")}
            >
              <IconComparison />
              <span className="sidebar__text">{t("nav.comparison")}</span>
            </button>
          </li>
        )}
        {showFormat && (
          <li>
            <button
              type="button"
              className="sidebar__item"
              aria-current={view === "format" ? "page" : undefined}
              aria-label={collapsed ? formatLabel : undefined}
              title={collapsed ? formatLabel : undefined}
              onClick={() => onNavigate("format")}
            >
              <IconFormat />
              <span className="sidebar__text">
                {t("nav.format")}
                {formatHint && <>{" "}<span className="sidebar__hint">{formatHint}</span></>}
              </span>
            </button>
          </li>
        )}
        {onOpenNotes && (
          <li>
            <button
              type="button"
              className="sidebar__item"
              aria-label={collapsed ? notesLabel : undefined}
              title={collapsed ? notesLabel : undefined}
              onClick={onOpenNotes}
            >
              <IconNotes />
              <span className="sidebar__text">
                {t("nav.notes")}
                {notesCount > 0 && <>{" "}<span className="sidebar__hint">{t("nav.notesCount", { count: notesCount })}</span></>}
              </span>
            </button>
          </li>
        )}
        {onOpenAssistant && (
          <li>
            <button
              type="button"
              className={`sidebar__item${assistantOpen ? " sidebar__item--active" : ""}`}
              aria-expanded={assistantOpen}
              aria-label={collapsed ? t("nav.assistant") : undefined}
              title={collapsed ? t("nav.assistant") : undefined}
              onClick={onOpenAssistant}
            >
              <IconAssistant />
              <span className="sidebar__text">{t("nav.assistant")}</span>
            </button>
          </li>
        )}
      </ul>
      {account}
    </nav>
  );
}
