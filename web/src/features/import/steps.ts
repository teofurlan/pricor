import type { SessionState } from "../../shared/api/types";
import type { TextKey } from "../../shared/i18n";
import type { StepId } from "../../shared/ui/organisms/Stepper";

// Steps that change the plan; the server refuses them once the import is approved.
export const PLAN_STEPS: StepId[] = ["header", "columns", "questions"];

export const TITLES: Record<StepId, { title: TextKey; lede: TextKey }> = {
  upload: { title: "title.upload", lede: "lede.upload" },
  header: { title: "title.header", lede: "lede.header" },
  columns: { title: "title.columns", lede: "lede.columns" },
  questions: { title: "title.questions", lede: "lede.questions" },
  preview: { title: "title.preview", lede: "lede.preview" },
  format: { title: "title.format", lede: "lede.format" },
  approve: { title: "title.approve", lede: "lede.approve" },
};

/** How long starting an import may take before the generic wait line gives way to the note that the model is getting ready. */
export const SLOW_START_MS = 5000;

/** Where a fresh import starts: the technical steps only when something in them needs the user. */
export function firstStep(session: SessionState): StepId {
  if (session.mode === "reuse" && session.changes.length > 0) return "columns";
  return stepAfterColumns(session);
}

export function stepAfterColumns(session: SessionState): StepId {
  if (session.status === "role_confirmation_required") return "columns";
  return session.status === "questions_pending" || session.status === "fx_rate_required" ? "questions" : "preview";
}
