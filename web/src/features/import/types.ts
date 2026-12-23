import type { PreviewFilter } from "../../shared/api/types";

/** A filter a citation asked for, applied once the preview of its session is on screen. */
export interface PendingCitationFilter {
  sessionId: string;
  filter: PreviewFilter;
  rowNumber: number | null;
}

/** The views of a signed import. */
export type ApproveTab = "files" | "report" | "store";
