import type { ReactNode } from "react";
import type { Activity, CheapestChange } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatDecimalText, formatInteger } from "../../shared/lib/decimalText";
import { formatDate } from "../../shared/lib/date";
import { CheapestChangeList } from "../comparison";
import { dayPart, summarizeWeek } from "./home";

export interface HomeViewProps {
  state: "loading" | "ready" | "error";
  activity: Activity | null;
  /** Compared products whose cheapest supplier a list of this week changed. */
  cheapest?: CheapestChange[];
  onUpload(): void;
  onRetry?: () => void;
  onOpenFormat?: () => void;
  onOpenSuppliers?: () => void;
  onOpenComparedProduct?: (id: string) => void;
  formatHint?: string;
  /** Injected so the greeting and the 7-day window are deterministic in tests. */
  now?: Date;
}

const MARK = "\u0000";
const RECENT_LIMIT = 5;

function UploadAction({ onUpload }: { onUpload(): void }) {
  const { t } = useI18n();
  return (
    <div className="home__cta">
      <button type="button" className="home__upload" onClick={onUpload}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        <span>{t("home.upload.title")}</span>
      </button>
      <span className="home__upload-hint">{t("home.upload.hint")}</span>
    </div>
  );
}

function FormatCard({ formatHint, onOpenFormat }: { formatHint?: string; onOpenFormat(): void }) {
  const { t } = useI18n();
  return (
    <section className="home-card home-format" aria-labelledby="home-format">
      <h2 id="home-format">{t("home.format.title")}</h2>
      {formatHint && <p className="home-format__status">{t("home.format.current", { hint: formatHint })}</p>}
      <p className="home-format__body">{t("home.format.body")}</p>
      <button type="button" className="home-card__action" onClick={onOpenFormat}>
        {t("home.format.action")}
      </button>
    </section>
  );
}

export function HomeView({
  state,
  activity,
  cheapest = [],
  onUpload,
  onRetry,
  onOpenFormat,
  onOpenSuppliers,
  onOpenComparedProduct,
  formatHint,
  now = new Date(),
}: HomeViewProps) {
  const { t, language } = useI18n();
  const greeting = t(`home.greeting.${dayPart(now.getHours())}` as "home.greeting.morning");
  const week = activity ? summarizeWeek(activity, now.getTime()) : null;
  const isEmpty = state === "ready" && activity !== null && activity.imports.length === 0;
  const hasActivity = state === "ready" && activity !== null && activity.imports.length > 0;
  const recentImports = hasActivity && activity
    ? [...activity.imports]
        .sort((a, b) => Date.parse(b.approved_at) - Date.parse(a.approved_at))
        .slice(0, RECENT_LIMIT)
    : [];

  let headline: ReactNode = null;
  if (state === "ready" && activity) {
    if (activity.imports.length === 0) {
      headline = t("home.empty");
    } else if (week && week.increases !== null && week.increases > 0) {
      const [before, after = ""] = t(week.increases === 1 ? "home.headline.one" : "home.headline.other", { count: MARK }).split(MARK);
      headline = <>{before}<strong className="home-up">{formatInteger(week.increases, language)}</strong>{after}</>;
    } else if (week && week.imports.length > 0) {
      headline = t("home.headline.none");
    } else {
      headline = t("home.headline.quiet");
    }
  }

  return (
    <section className="home" aria-labelledby="home-title">
      <header className="home__head">
        <div className="home__intro">
          <h1 id="home-title" className="home__title">{greeting}</h1>
          {state === "loading" && <p className="home__sub" role="status">{t("home.loading")}</p>}
          {headline && <p className="home__sub">{headline}</p>}
        </div>
        <UploadAction onUpload={onUpload} />
      </header>

      {state === "error" && (
        <div className="home-alert" role="alert">
          <div className="home-alert__text">
            <strong>{t("home.error")}</strong>
            <span>{t("home.error.hint")}</span>
          </div>
          {onRetry && (
            <button type="button" className="home-alert__retry" onClick={onRetry}>
              {t("home.retry")}
            </button>
          )}
        </div>
      )}

      {state === "loading" && (
        <div className="home__grid" aria-hidden="true">
          <div className="home-card home-skeleton">
            <span className="home-skeleton__bar home-skeleton__bar--title" />
            <span className="home-skeleton__bar" />
            <span className="home-skeleton__bar" />
            <span className="home-skeleton__bar home-skeleton__bar--short" />
          </div>
          {onOpenFormat && <FormatCard formatHint={formatHint} onOpenFormat={onOpenFormat} />}
        </div>
      )}

      {state === "error" && onOpenFormat && (
        <div className="home__grid">
          <FormatCard formatHint={formatHint} onOpenFormat={onOpenFormat} />
        </div>
      )}

      {isEmpty && (
        <div className="home__grid">
          <section className="home-card" aria-labelledby="home-steps">
            <h2 id="home-steps">{t("home.steps.title")}</h2>
            <ol className="home-steps">
              <li>
                <span className="home-steps__num" aria-hidden="true">1</span>
                <div>
                  <strong>{t("home.steps.1.title")}</strong>
                  <p>{t("home.steps.1.body")}</p>
                </div>
              </li>
              <li>
                <span className="home-steps__num" aria-hidden="true">2</span>
                <div>
                  <strong>{t("home.steps.2.title")}</strong>
                  <p>{t("home.steps.2.body")}</p>
                </div>
              </li>
              <li>
                <span className="home-steps__num" aria-hidden="true">3</span>
                <div>
                  <strong>{t("home.steps.3.title")}</strong>
                  <p>{t("home.steps.3.body")}</p>
                </div>
              </li>
            </ol>
          </section>
          {onOpenFormat && (
            <div className="home__side">
              <FormatCard formatHint={formatHint} onOpenFormat={onOpenFormat} />
            </div>
          )}
        </div>
      )}

      {hasActivity && activity && (
        <div className="home__grid">
          <div className="home__primary">
            {cheapest.length > 0 && (
              <section className="home-card" aria-labelledby="home-cheapest">
                <h2 id="home-cheapest">{t("home.cheapest.title")}</h2>
                <CheapestChangeList changes={cheapest} labelledBy="home-cheapest" withSource onOpenProduct={onOpenComparedProduct} />
              </section>
            )}
            {week && week.top.length > 0 && (
              <section className="home-card" aria-labelledby="home-increases">
                <h2 id="home-increases">{t("home.increases.title")}</h2>
                <ul className="home-rows">
                  {week.top.map((row, index) => (
                    <li key={`${row.supplier_name}:${row.supplier_code}:${index}`}>
                      <span>
                        {row.description}
                        <small>{row.supplier_name}</small>
                      </span>
                      <span className="home-fig" title={t("home.increases.cost")}>$ {formatDecimalText(row.current_cost, language)}</span>
                      <span className="home-fig home-up">
                        {row.change_pct === null ? "" : `+${formatDecimalText(row.change_pct, language)} %`}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <section className="home-card" aria-labelledby="home-recent">
              <h2 id="home-recent">{t("home.recent.title")}</h2>
              <ul className="home-rows home-rows--two">
                {recentImports.map((item) => (
                  <li key={item.import_id}>
                    <span>
                      {item.supplier_name}
                      <small>
                        {t(item.product_count === 1 ? "home.recent.products.one" : "home.recent.products.other", {
                          count: formatInteger(item.product_count, language),
                        })}
                      </small>
                    </span>
                    <span className="home-fig home-muted">{formatDate(item.approved_at)}</span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
          <div className="home__side">
            {activity.suppliers.length > 0 && (
              <section className="home-card" aria-labelledby="home-suppliers">
                <h2 id="home-suppliers">{t("home.suppliers.title")}</h2>
                <ul className="home-rows home-rows--two">
                  {activity.suppliers.map((supplier) => (
                    <li key={supplier.supplier_name}>
                      <span>{supplier.supplier_name}</span>
                      <span className="home-fig home-muted">{t("home.suppliers.last", { date: formatDate(supplier.last_approved_at) })}</span>
                    </li>
                  ))}
                </ul>
                {onOpenSuppliers && (
                  <button type="button" className="home-card__action" onClick={onOpenSuppliers}>
                    {t("home.suppliers.action")}
                  </button>
                )}
              </section>
            )}
            {onOpenFormat && <FormatCard formatHint={formatHint} onOpenFormat={onOpenFormat} />}
          </div>
        </div>
      )}
    </section>
  );
}
