import { useI18n, type TextKey } from "../../i18n";

export type StepId = "upload" | "header" | "columns" | "questions" | "preview" | "format" | "approve";
export interface StepItem {
  id: StepId;
  state: "done" | "current" | "upcoming";
  /** A finished step that can no longer change, such as the plan of an approved import. */
  locked?: boolean;
}

/** What the user sees: three stages, however many technical steps sit behind them. */
const STAGES: { label: TextKey; steps: StepId[] }[] = [
  { label: "stage.file", steps: ["upload"] },
  { label: "stage.questions", steps: ["header", "columns", "questions"] },
  { label: "stage.sign", steps: ["preview", "format", "approve"] },
];

/** The step a finished stage takes the user back to. */
const LANDING: Record<number, StepId> = { 0: "upload", 1: "questions", 2: "preview" };

/** Progress through the import in three stages. Finished stages can be revisited unless locked; later ones cannot be skipped to. */
export function Stepper({ steps, onSelect }: { steps: StepItem[]; onSelect(id: StepId): void }) {
  const { t } = useI18n();
  const stages = STAGES.map((stage, position) => {
    const inside = steps.filter((step) => stage.steps.includes(step.id));
    const state: StepItem["state"] = inside.some((step) => step.state === "current")
      ? "current"
      : inside.length > 0 && inside.every((step) => step.state === "done")
        ? "done"
        : "upcoming";
    const locked = state === "done" && inside.every((step) => step.locked);
    const landing = inside.find((step) => step.id === LANDING[position] && !step.locked) ?? [...inside].reverse().find((step) => !step.locked);
    return { label: stage.label, state, locked, landing: landing?.id ?? LANDING[position] };
  });
  const position = Math.max(1, stages.findIndex((stage) => stage.state === "current") + 1);
  return (
    <nav aria-label={t("step.position", { n: position })}>
      <ol className="progress">
        {stages.map((stage) => (
          <li
            key={stage.label}
            className={`progress__item progress__item--${stage.state}`}
            aria-current={stage.state === "current" ? "step" : undefined}
            title={stage.locked ? t("step.lockedHint") : undefined}
          >
            <span className="progress__bar" aria-hidden="true" />
            {stage.locked ? (
              <span className="progress__label">
                {t(stage.label)} <span className="progress__lock">{t("step.locked")}</span>
              </span>
            ) : stage.state === "done" ? (
              <button type="button" className="progress__link" onClick={() => onSelect(stage.landing)}>
                {t(stage.label)}
              </button>
            ) : (
              <span className="progress__label">{t(stage.label)}</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
