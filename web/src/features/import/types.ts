import type { PreviewFilter } from "../../shared/api/types";

/** A filter a citation asked for, applied once the preview of its session is on screen. */
export interface PendingCitationFilter {
  sessionId: string;
  filter: PreviewFilter;
  rowNumber: number | null;
}

/** What happened when Home asked to resume an import. */
export type ResumeOutcome = "opened" | "gone" | "approved" | "failed" | "busy" | "superseded";

/** What dropping the upload queue would lose. */
export interface QueueLoss {
  /** Files still waiting, which exist only in this browser. */
  files: boolean;
  /** The single download of the files already approved. */
  combined: boolean;
}
