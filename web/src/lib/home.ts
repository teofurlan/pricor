import type { Activity, ActivityIncrease, ActivityImport } from "../shared/api/types";

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;
const TOP = 5;

export interface WeekSummary {
  /** Imports approved in the last 7 days. */
  imports: ActivityImport[];
  /** Products that rose, summed over those imports; null when no import carries a comparison. */
  increases: number | null;
  top: Array<ActivityIncrease & { supplier_name: string }>;
}

function pctValue(increase: ActivityIncrease): number {
  return increase.change_pct === null ? Number.NEGATIVE_INFINITY : Number.parseFloat(increase.change_pct);
}

/** What happened in the last 7 days, from the approved imports the server reported. */
export function summarizeWeek(activity: Activity, now: number = Date.now()): WeekSummary {
  const imports = activity.imports.filter((item) => {
    const approvedAt = Date.parse(item.approved_at);
    return Number.isFinite(approvedAt) && approvedAt >= now - WEEK_MS && approvedAt <= now + 60_000;
  });
  const compared = imports.filter((item) => item.changes !== null);
  const increases = compared.length > 0 ? compared.reduce((sum, item) => sum + (item.changes?.increases ?? 0), 0) : null;
  const top = compared
    .flatMap((item) => (item.changes?.top_increases ?? []).map((row) => ({ ...row, supplier_name: item.supplier_name })))
    .sort((a, b) => pctValue(b) - pctValue(a))
    .slice(0, TOP);
  return { imports, increases, top };
}

/** An ISO date-time as dd/mm/aaaa in the user's local time. */
export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
}

export type DayPart = "morning" | "afternoon" | "evening";

export function dayPart(hour: number): DayPart {
  if (hour >= 6 && hour < 13) return "morning";
  if (hour >= 13 && hour < 20) return "afternoon";
  return "evening";
}
