import { useI18n } from "../../i18n";

/** The places a user can be in the shell. "home" is slotted in once the Home view exists. */
export type ShellView = "home" | "upload";

export interface SidebarProps {
  view: ShellView;
  onNavigate(view: ShellView): void;
  /** When omitted, the item is not shown: only working destinations appear. */
  onOpenFormat?: () => void;
  formatHint?: string;
  onOpenNotes?: () => void;
  notesCount?: number;
}

export function Sidebar({ view, onNavigate, onOpenFormat, formatHint, onOpenNotes, notesCount = 0 }: SidebarProps) {
  const { t } = useI18n();
  return (
    <nav className="sidebar" aria-label={t("nav.label")}>
      <div className="sidebar__brand">{t("app.name")}</div>
      <ul className="sidebar__nav">
        <li>
          <button type="button" className="sidebar__item" aria-current={view === "home" ? "page" : undefined} onClick={() => onNavigate("home")}>
            {t("nav.home")}
          </button>
        </li>
        <li>
          <button type="button" className="sidebar__item" aria-current={view === "upload" ? "page" : undefined} onClick={() => onNavigate("upload")}>
            {t("nav.upload")}
          </button>
        </li>
        {onOpenFormat && (
          <li>
            <button type="button" className="sidebar__item" onClick={onOpenFormat}>
              {t("nav.format")}
              {formatHint && <>{" "}<span className="sidebar__hint">{formatHint}</span></>}
            </button>
          </li>
        )}
        {onOpenNotes && (
          <li>
            <button type="button" className="sidebar__item" onClick={onOpenNotes}>
              {t("nav.notes")}
              {notesCount > 0 && <>{" "}<span className="sidebar__hint">{t("nav.notesCount", { count: notesCount })}</span></>}
            </button>
          </li>
        )}
      </ul>
      <p className="sidebar__private">{t("nav.private")}</p>
    </nav>
  );
}
