import { IMPORT_PROGRESS_STAGES, type ImportProgressStage } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";

interface Props {
  stage: ImportProgressStage | null;
  fallbackText: string;
  slowStart: boolean;
  showLoader?: boolean;
}

const PROGRESS_KEY: Record<ImportProgressStage, `import.progress.${ImportProgressStage}`> = {
  reading: "import.progress.reading",
  profiling: "import.progress.profiling",
  classifying: "import.progress.classifying",
  building_plan: "import.progress.building_plan",
};

const STAGE_KEY: Record<ImportProgressStage, `import.stage.${ImportProgressStage}`> = {
  reading: "import.stage.reading",
  profiling: "import.stage.profiling",
  classifying: "import.stage.classifying",
  building_plan: "import.stage.building_plan",
};

/** Live first-import stage indicator styled as a printed tape rule. */
export function ImportProgress({ stage, fallbackText, slowStart, showLoader = false }: Props) {
  const { t } = useI18n();
  const activeIndex = stage ? IMPORT_PROGRESS_STAGES.indexOf(stage) : -1;
  const headline = stage ? t(PROGRESS_KEY[stage]) : fallbackText;

  return (
    <div className="working working--progress" role="status" aria-live="polite">
      {showLoader ? (
        <TapeLoader size="small" text={headline} announce={false} />
      ) : (
        <span className="working__headline">{headline}</span>
      )}
      {stage && (
        <ol className="import-progress" aria-label={t("import.progress.label")}>
          {IMPORT_PROGRESS_STAGES.map((item, index) => {
            const state = index < activeIndex ? "done" : index === activeIndex ? "current" : "pending";
            return (
              <li
                key={item}
                className="import-progress__step"
                data-state={state}
                aria-current={state === "current" ? "step" : undefined}
              >
                <span className="import-progress__num" aria-hidden="true">{index + 1}</span>
                <span>{t(STAGE_KEY[item])}</span>
              </li>
            );
          })}
        </ol>
      )}
      {slowStart && stage && (
        <p className="working__note">{t("common.working.slowStart")}</p>
      )}
    </div>
  );
}
