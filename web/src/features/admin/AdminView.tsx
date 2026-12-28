import type { RefObject } from "react";
import type { DailyTotals, UsageEvent } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { APP_EVENTS, EVENTS, SIGN_EVENTS, shortDay, total } from "./totals";

export type AdminState =
  | { kind: "loading" }
  | { kind: "off" }
  | { kind: "signed-out"; expired?: boolean }
  | { kind: "forbidden" }
  | { kind: "failed" }
  | { kind: "ready"; days: DailyTotals };

export interface AdminViewProps {
  state: AdminState;
  now: Date;
  busy: boolean;
  googleButton: RefObject<HTMLDivElement | null>;
  onRetry(): void;
  onRefresh(): void;
  onSignOut(): void;
}

const SPANS: readonly { key: TextKey; days: number | null }[] = [
  { key: "admin.span.week", days: 7 },
  { key: "admin.span.month", days: 30 },
  { key: "admin.span.all", days: null },
];

const label = (event: UsageEvent): TextKey => `admin.event.${event}`;

export function AdminView({ state, now, busy, googleButton, onRetry, onRefresh, onSignOut }: AdminViewProps) {
  const { t } = useI18n();
  const signingIn = state.kind === "signed-out" || state.kind === "forbidden";

  return (
    <div className="admin">
      {state.kind === "loading" && <p className="admin-note" role="status">{t("admin.loading")}</p>}
      {state.kind === "off" && <p className="admin-note">{t("admin.off")}</p>}
      {state.kind === "signed-out" && (
        <p className="admin-note">{t(state.expired ? "admin.expired" : "admin.signIn")}</p>
      )}
      {state.kind === "forbidden" && <p className="admin-note admin-note--error" role="alert">{t("admin.forbidden")}</p>}
      {/* Google draws its button here; the node stays mounted so it survives state changes. */}
      <div ref={googleButton} className="admin-google" hidden={!signingIn} />
      {state.kind === "failed" && (
        <div role="alert">
          <p className="admin-note admin-note--error">{t("admin.failed")}</p>
          <button type="button" className="admin-button" onClick={onRetry}>{t("admin.retry")}</button>
        </div>
      )}
      {state.kind === "ready" && (
        <>
          <div className="admin-actions">
            <button type="button" className="admin-button" onClick={onRefresh} disabled={busy}>
              {t(busy ? "admin.refreshing" : "admin.refresh")}
            </button>
            <button type="button" className="admin-button admin-button--quiet" onClick={onSignOut}>{t("admin.signOut")}</button>
          </div>
          {Object.keys(state.days).length === 0 ? (
            <p className="admin-note">{t("admin.empty")}</p>
          ) : (
            <Totals days={state.days} now={now} />
          )}
        </>
      )}
    </div>
  );
}

function Totals({ days, now }: { days: DailyTotals; now: Date }) {
  const { t } = useI18n();
  const recorded = Object.keys(days).sort().reverse();

  return (
    <>
      <section className="admin-sheet">
        <h2 id="admin-summary">{t("admin.summary")}</h2>
        <table className="admin-table" aria-labelledby="admin-summary">
          <thead>
            <tr>
              <th scope="col">{t("admin.action")}</th>
              {SPANS.map((span) => <th key={span.key} scope="col" className="admin-figure">{t(span.key)}</th>)}
            </tr>
          </thead>
          {[{ title: "admin.group.app" as const, events: APP_EVENTS }, { title: "admin.group.signs" as const, events: SIGN_EVENTS }].map((group) => (
            <tbody key={group.title}>
              <tr><th scope="rowgroup" colSpan={SPANS.length + 1} className="admin-group">{t(group.title)}</th></tr>
              {group.events.map((event) => (
                <tr key={event}>
                  <th scope="row">{t(label(event))}</th>
                  {SPANS.map((span) => <td key={span.key} className="admin-figure">{total(days, event, span.days, now)}</td>)}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </section>
      <section className="admin-sheet">
        <h2 id="admin-daily">{t("admin.daily")}</h2>
        <div className="admin-scroll" tabIndex={0} role="region" aria-labelledby="admin-daily">
          <table className="admin-table admin-table--daily">
            <thead>
              <tr>
                <th scope="col">{t("admin.day")}</th>
                {EVENTS.map((event) => <th key={event} scope="col" className="admin-figure">{t(label(event))}</th>)}
              </tr>
            </thead>
            <tbody>
              {recorded.map((day) => (
                <tr key={day}>
                  <th scope="row" className="admin-day">{shortDay(day)}</th>
                  {EVENTS.map((event) => <td key={event} className="admin-figure">{days[day][event] ?? 0}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
