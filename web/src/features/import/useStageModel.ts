import type { Question, SessionState } from "../../shared/api/types";
import { formatDecimalText } from "../../shared/lib/decimalText";
import { formatTypedValue } from "../../shared/i18n/serverText";
import { useI18n } from "../../shared/i18n";
import type { StepId, StepItem } from "../../shared/ui/organisms/Stepper";
import { currencyMismatchText } from "./CurrencyMismatchNotice";
import type { Assumption } from "./RemitoSummary";
import { PLAN_STEPS } from "./steps";

/** Stage 3 is the remito and what hangs off it: the preview and the signing. */
export function isStageThree(step: StepId): boolean {
  return step === "preview" || step === "approve";
}

interface Args {
  session: SessionState | null;
  step: StepId;
  headerNeeded: boolean;
  columnsOpened: boolean;
  queueDone: boolean;
  rowsOpen: boolean;
  reportOpen: boolean;
  askedQuestions: Question[];
  effectiveAnswers: Record<string, string>;
  select(id: StepId): void;
  setReopenId(id: string | null): void;
}

/** What the current step shows and how the stepper reads; derived from the session, never stored. */
export function useStageModel({
  session, step, headerNeeded, columnsOpened, queueDone, rowsOpen, reportOpen,
  askedQuestions, effectiveAnswers, select, setReopenId,
}: Args) {
  const { t, language } = useI18n();

  // What stage 3 shows: the remito before signing, the signed remito after, and the rows/report when asked for.
  const reviewing = session !== null && isStageThree(step) && !session.approved;
  const showRemito = reviewing && !(step === "preview" && (rowsOpen || reportOpen));
  const showSigned = session !== null && session.approved && step === "approve";
  const showDetail = session !== null && step === "preview" && (rowsOpen || session.approved);
  const showPreviewReport = reviewing && step === "preview" && reportOpen;

  const visibleQuestions = session
    ? askedQuestions.filter(
        (item) => session.questions.some((open) => open.id === item.id) || item.id in effectiveAnswers,
      )
    : [];

  const order: StepId[] = [
    "upload",
    ...(headerNeeded ? (["header"] as const) : []),
    ...(columnsOpened || step === "columns" ? (["columns"] as const) : []),
    "questions",
    "preview",
    "approve",
  ];
  const current = order.indexOf(step);
  const steps: StepItem[] = order.map((id, position) => ({
    id,
    state: position < current ? "done" : position === current ? "current" : "upcoming",
    locked: session?.approved === true && PLAN_STEPS.includes(id),
  }));
  const previousStep = !queueDone
    ? steps.slice(0, current).reverse().find((item) => !item.locked) ?? null
    : null;

  // One line per answer that shapes a cost, as the session exposes them; never a guess.
  const assumptions: Assumption[] = session
    ? [
        ...visibleQuestions
          .filter((item) => item.id in effectiveAnswers)
          .map((item) => {
            const token = effectiveAnswers[item.id];
            const option = item.options.find((candidate) => candidate.token === token);
            return {
              id: item.id,
              item: option ? option.label[language] : t("question.custom.chosen", { value: formatTypedValue(item.id, token, language) }),
              question: item.text[language],
              ...(session.reused_answers?.includes(item.id) ? { reused: true } : {}),
              ...(item.id === "currency" && session.currency_mismatch
                ? { warning: currencyMismatchText("remito.currencyMismatch", session.currency_mismatch, t, language) }
                : {}),
            };
          }),
        ...(session.fx?.snapshot
          ? [{
              id: "fx",
              item: t("remito.rate", { rate: t("fx.rateLine", { from: session.fx.from, to: session.fx.to, rate: formatDecimalText(session.fx.snapshot.rate, language) }) }),
            }]
          : []),
      ]
    : [];
  const changeAssumption = (assumption: Assumption) => {
    setReopenId(assumption.id === "fx" ? null : assumption.id);
    select("questions");
  };

  return {
    steps, previousStep, visibleQuestions, assumptions, changeAssumption,
    showRemito, showSigned, showDetail, showPreviewReport,
  };
}
