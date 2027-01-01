import type { CurrencyMismatch, Language, Question } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";

type Translate = ReturnType<typeof useI18n>["t"];

/** How many rows of the file are in another currency than the one chosen for the whole list. */
export function currencyMismatchText(
  key: "question.mismatch.body" | "remito.currencyMismatch",
  mismatch: CurrencyMismatch,
  t: Translate,
  language: Language,
): string {
  return t(mismatch.rows === 1 ? `${key}.one` : `${key}.other`, {
    chosen: mismatch.chosen,
    rows: formatInteger(mismatch.rows, language),
    total: formatInteger(mismatch.total_rows, language),
    found: mismatch.found.join(", "),
  });
}

interface Props {
  question: Question;
  mismatch: CurrencyMismatch;
  disabled?: boolean;
  onAnswer(questionId: string, option: string, confirmed?: boolean): void;
}

/** The chosen currency contradicts the file: use what the file says, or confirm it anyway. */
export function CurrencyMismatchNotice({ question, mismatch, disabled = false, onAnswer }: Props) {
  const { t, language } = useI18n();
  const detected = question.options.find((option) => option.token.startsWith("map:"));
  return (
    <section className="question__conflict" role="alert" aria-label={t("question.mismatch.title")}>
      <p className="question__conflict-title">{t("question.mismatch.title")}</p>
      <p className="question__conflict-body">{currencyMismatchText("question.mismatch.body", mismatch, t, language)}</p>
      <div className="actions">
        {detected && (
          <Button variant="primary" disabled={disabled} onClick={() => onAnswer(question.id, detected.token)}>
            {t("question.mismatch.useFile")}
          </Button>
        )}
        <Button disabled={disabled} onClick={() => onAnswer(question.id, mismatch.chosen, true)}>
          {t("question.mismatch.confirm", { chosen: mismatch.chosen })}
        </Button>
      </div>
    </section>
  );
}
