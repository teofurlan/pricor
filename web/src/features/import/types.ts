import type { PreviewFilter } from "../../shared/api/types";

/** A filter a citation asked for, applied once the preview of its session is on screen. */
export interface PendingCitationFilter {
  sessionId: string;
  filter: PreviewFilter;
  rowNumber: number | null;
}

/** What happened when Home asked to resume an import. */
export type ResumeOutcome = "opened" | "gone" | "approved" | "failed" | "busy" | "superseded";
