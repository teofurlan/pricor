import type { ReactNode } from "react";
import type { Activity } from "../../api/types";
import { useI18n } from "../../i18n";
import { formatDecimalText, formatInteger } from "../../lib/decimalText";
import { dayPart, formatDate, summarizeWeek } from "../../lib/home";

export interface HomeViewProps {
  state: "loading" | "ready" | "error";
  activity: Activity | null;
  onUpload(): void;
  /** Injected so the greeting and the 7-day window are deterministic in tests. */
  now?: Date;
}

const MARK = "\u0000";

function UploadCard({ onUpload }: { onUpload(): void }) {
  const { t } = useI18n();
  return (
    <button type="button" className="home-add" onClick={onUpload}>
      <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <path d="M12 5v14M5 12h14" />
      </svg>
      <strong>{t("home.upload.title")}</strong>
      <span>{t("home.upload.hint")}</span>
    </button>
  );
}

export function HomeView({ state, activity, onUpload, now = new Date() }: HomeViewProps) {
  const { t, language } = useI18n();
  const greeting = t(`home.greeting.${dayPart(now.getHours())}` as "home.greeting.morning");
  const week = activity ? summarizeWeek(activity, now.getTime()) : null;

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
      <h1 id="home-title" className="home__title">{greeting}</h1>
      {state === "loading" && <p className="home__sub" role="status">{t("home.loading")}</p>}
      {state === "error" && <p className="home__sub home__error" role="alert">{t("home.error")}</p>}
      {headline && <p className="home__sub">{headline}</p>}

      <div className="home__grid">
        {state === "ready" && week && week.top.length > 0 && (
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
        <div className="home__side">
          <UploadCard onUpload={onUpload} />
          {state === "ready" && activity && activity.suppliers.length > 0 && (
            <section className="home-card" aria-labelledby="home-suppliers">
              <h2 id="home-suppliers">{t("home.suppliers.title")}</h2>
              <ul className="home-rows">
                {activity.suppliers.map((supplier) => (
                  <li key={supplier.supplier_name}>
                    <span>{supplier.supplier_name}</span>
                    <span className="home-fig home-muted">{t("home.suppliers.last", { date: formatDate(supplier.last_approved_at) })}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </section>
  );
}
