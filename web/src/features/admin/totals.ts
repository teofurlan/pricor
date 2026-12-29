import type { DailyTotals, UsageEvent } from "../../shared/api/types";

/** Order of the funnel: what a visitor does first comes first. */
export const APP_EVENTS: readonly UsageEvent[] = ["landing_visit", "visit", "account_created", "import_started", "approved", "downloaded"];
export const SIGN_EVENTS: readonly UsageEvent[] = ["signs_visit", "signs_list_loaded", "signs_printed"];
export const EVENTS: readonly UsageEvent[] = [...APP_EVENTS, ...SIGN_EVENTS];

const ARGENTINA_OFFSET_MS = 3 * 60 * 60 * 1000;

/** The ISO day `back` days before `now`, in Argentina (the days the server counts by). */
export function argentineDay(now: Date, back = 0): string {
  return new Date(now.getTime() - ARGENTINA_OFFSET_MS - back * 86_400_000).toISOString().slice(0, 10);
}

/** Sum of `event` over the last `span` days including today; every day when `span` is null. */
export function total(days: DailyTotals, event: UsageEvent, span: number | null, now: Date): number {
  const from = span === null ? "" : argentineDay(now, span - 1);
  return Object.entries(days).reduce((sum, [day, counts]) => (day >= from ? sum + (counts[event] ?? 0) : sum), 0);
}

/** `2026-12-28` as `28/12/2026`, without going through the reader's time zone. */
export function shortDay(day: string): string {
  return day.split("-").reverse().join("/");
}
