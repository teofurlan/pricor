import { useI18n } from "../../shared/i18n";

export interface SignInNudgeProps {
  /** Inside an already tinted container (like `.remito__done`), sit behind a hairline instead of a nested card. */
  embedded?: boolean;
  onDismiss(): void;
}

/** One-time contextual nudge after the first successful export; inline, dismissable, never blocking. */
export function SignInNudge({ embedded = false, onDismiss }: SignInNudgeProps) {
  const { t } = useI18n();
  return (
    <aside
      className={`signin-nudge${embedded ? " signin-nudge--embedded" : ""}`}
      aria-label={t("nudge.export.label")}
    >
      <p className="signin-nudge__text">
        {t("nudge.export.prefix")}{" "}
        <a className="signin-nudge__link" href="/ingresar">
          {t("nudge.export.cta")}
        </a>
      </p>
      <button
        type="button"
        className="signin-nudge__dismiss"
        aria-label={t("nudge.dismiss")}
        title={t("nudge.dismiss")}
        onClick={onDismiss}
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M4 4l8 8M12 4l-8 8" />
        </svg>
      </button>
    </aside>
  );
}
