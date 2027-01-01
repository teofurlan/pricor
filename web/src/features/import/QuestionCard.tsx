import { useId, useState } from "react";
import type { CurrencyMismatch, Language, Memory, Question } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatTypedValue, localizeServerText } from "../../shared/i18n/serverText";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";
import { SuggestionBadge } from "./SuggestionBadge";
import { CurrencyMismatchNotice } from "./CurrencyMismatchNotice";
import { MemoryCitation } from "../memory";
import { acceptedModelSuggestion, RememberSuggestion } from "../memory";

interface Props {
  question: Question;
  answer: string | undefined;
  /** Set when the answer just given contradicts the currencies of the file. */
  mismatch?: CurrencyMismatch | null;
  onAnswer(questionId: string, option: string, confirmed?: boolean): void;
  disabled?: boolean;
  memories?: Memory[];
  /** The note given with the file, quoted when the suggestion cites it. */
  note?: string | null;
  onRemember?(questionId: string): Promise<string | null>;
  /** An option Gemma suggested in the side conversation; marked, never selected. */
  chatSuggestion?: string | null;
}

const NUMBER = /^[0-9]+(?:[.,][0-9]+)?$/;
const NOTE_PREVIEW_CHARS = 160;

function previewNote(note: string): string {
  const flat = note.replace(/\s+/g, " ").trim();
  return flat.length > NOTE_PREVIEW_CHARS ? `${flat.slice(0, NOTE_PREVIEW_CHARS).trimEnd()}…` : flat;
}

function optionText(question: Question, token: string, language: Language): string {
  const listed = question.options.find((option) => option.token === token);
  if (listed) return listed.label[language];
  if (token.startsWith("constant:")) return formatTypedValue(question.id, token, language);
  return token;
}

/**
 * The `constant:` token for a typed value, or null when the server would refuse it.
 * A decimal comma is accepted and sent with a decimal point.
 */
function customToken(questionId: string, text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  if (questionId === "discounts") {
    const parts = trimmed.split("+").map((part) => part.trim());
    if (parts.length === 0 || parts.some((part) => !NUMBER.test(part))) return null;
    const normalized = parts.map((part) => part.replace(",", "."));
    if (normalized.some((part) => Number(part) > 100)) return null;
    return `constant:${normalized.join("+")}`;
  }
  if (!NUMBER.test(trimmed)) return null;
  const value = trimmed.replace(",", ".");
  const number = Number(value);
  if (questionId === "vat_rate" && number > 100) return null;
  if (questionId === "units_per_pack" && number === 0) return null;
  return `constant:${value}`;
}

function invalidCustomKey(questionId: string) {
  if (questionId === "vat_rate") return "question.custom.invalidPercent" as const;
  if (questionId === "discounts") return "question.custom.invalidDiscounts" as const;
  return "question.custom.invalidPositive" as const;
}

/**
 * One closed question. Plain model suggestions are labeled without pre-selecting.
 * An uncontested assumption from the user's import note is pre-selected for one-tap
 * confirmation; a file-vs-note contradiction leaves nothing pre-selected and shows both sides.
 */
export function QuestionCard({ question, answer, mismatch = null, onAnswer, disabled = false, memories = [], note, onRemember, chatSuggestion = null }: Props) {
  const { t, language } = useI18n();
  const [custom, setCustom] = useState("");
  const customId = useId();
  const moreId = useId();
  const listed = question.options.some((option) => option.token === answer);
  const customAnswer = answer !== undefined && !listed ? formatTypedValue(question.id, answer, language) : null;
  const suggestionAccepted = acceptedModelSuggestion(question, answer);
  const primary = question.options.filter((option) => option.group !== "more");
  const more = question.options.filter((option) => option.group === "more");
  const token = customToken(question.id, custom);
  const customInvalid = custom.trim() !== "" && token === null;

  const pendingMismatch = answer === undefined && mismatch?.confirmed === false ? mismatch : null;
  const conflict = answer === undefined && pendingMismatch === null ? (question.note_conflict ?? null) : null;
  const prefillToken =
    answer === undefined && pendingMismatch === null && conflict === null && question.suggestion?.suggested_by === "note"
      ? question.suggestion.option
      : null;
  const prefillIsCustom =
    prefillToken !== null && !question.options.some((option) => option.token === prefillToken);
  const fileEvidenceText = conflict
    ? conflict.file_evidence
        .map((item) => item.sample.trim())
        .filter(Boolean)
        .join(", ")
    : "";
  const fileSideText = conflict
    ? [
        conflict.file_option ? optionText(question, conflict.file_option, language) : "",
        fileEvidenceText,
      ]
        .filter(Boolean)
        .join(" · ")
    : "";

  return (
    <fieldset className="question" disabled={disabled}>
      <legend className="question__text">{question.text[language]}</legend>
      {question.reason && <p className="question__reason">{t("question.reason", { reason: localizeServerText(question.reason, language) })}</p>}
      {question.model_phrasing && <p className="question__phrasing">{question.model_phrasing}</p>}
      {pendingMismatch && <CurrencyMismatchNotice question={question} mismatch={pendingMismatch} disabled={disabled} onAnswer={onAnswer} />}
      {conflict && (
        <section className="question__conflict" aria-label={t("question.conflict.title")}>
          <p className="question__conflict-title">{t("question.conflict.title")}</p>
          <dl className="question__conflict-sides">
            {fileSideText && (
              <>
                <dt>{t("question.conflict.file")}</dt>
                <dd>{fileSideText}</dd>
              </>
            )}
            <dt>{t("question.conflict.note")}</dt>
            <dd>
              <span>{optionText(question, conflict.note_option, language)}</span>
              {note?.trim() && <q className="question__conflict-quote">{previewNote(note)}</q>}
            </dd>
          </dl>
          <p className="question__conflict-body">{t("question.conflict.body")}</p>
        </section>
      )}
      <div className="question__options">
        {primary.map((option) => {
          const isSelected = answer === option.token;
          const isPrefilled = prefillToken === option.token;
          return (
            <button
              key={option.token}
              type="button"
              className={`choice choice--key${isSelected ? " choice--pressed" : ""}${isPrefilled ? " choice--prefilled" : ""}`}
              aria-pressed={isSelected}
              data-prefilled={isPrefilled ? "true" : undefined}
              disabled={disabled}
              onClick={() => onAnswer(question.id, option.token)}
            >
              <span className="choice__mark" aria-hidden="true">
                {isSelected || isPrefilled ? "✓" : ""}
              </span>
              <span className="choice__label">{option.label[language]}</span>
              {question.suggestion?.option === option.token && <SuggestionBadge suggestion={question.suggestion} />}
              {conflict?.file_option === option.token && <Badge tone="heuristics">{t("suggestion.file")}</Badge>}
              {conflict?.note_option === option.token && <Badge tone="user">{t("suggestion.note")}</Badge>}
              {chatSuggestion === option.token && <span className="badge badge--chat">{t("ask.suggested")}</span>}
            </button>
          );
        })}
      </div>
      {prefillToken !== null && (
        <div className="question__prefill-bar">
          <p className="question__prefill-hint">
            {prefillIsCustom
              ? `${t("question.notePrefill.hint")} (${optionText(question, prefillToken, language)})`
              : t("question.notePrefill.hint")}
          </p>
          <Button variant="primary" disabled={disabled} onClick={() => onAnswer(question.id, prefillToken)}>
            {t("question.notePrefill.confirm")}
          </Button>
        </div>
      )}
      {more.length > 0 && (
        <div className="question__custom">
          <label htmlFor={moreId}>{t("question.moreOptions")}</label>
          <select
            id={moreId}
            value={more.some((option) => option.token === answer) ? answer : ""}
            onChange={(event) => event.target.value && onAnswer(question.id, event.target.value)}
          >
            <option value="">{t("question.moreOptions")}</option>
            {more.map((option) => (
              <option key={option.token} value={option.token}>{option.label[language]}</option>
            ))}
          </select>
          {question.suggestion && more.some((option) => option.token === question.suggestion?.option) && (
            <>
              <span>{more.find((option) => option.token === question.suggestion?.option)?.label[language]}</span>
              <SuggestionBadge suggestion={question.suggestion} />
            </>
          )}
          {more.some((option) => option.token === chatSuggestion) && <span className="badge badge--chat">{t("ask.suggested")}</span>}
        </div>
      )}
      <MemoryCitation
        memoryIds={question.suggestion?.memory_ids}
        memories={memories}
        note={note}
        citesNote={conflict === null && question.suggestion?.cites_note === true}
      />
      {suggestionAccepted && onRemember && <RememberSuggestion questionId={question.id} disabled={disabled} onRemember={onRemember} />}
      {question.allows_custom && (
        <div className="question__custom">
          <label htmlFor={customId}>{t("question.custom.label")}</label>
          <input
            id={customId}
            inputMode={question.id === "discounts" ? "text" : "decimal"}
            value={custom}
            aria-invalid={customInvalid}
            aria-describedby={customInvalid ? `${customId}-error` : undefined}
            onChange={(event) => setCustom(event.target.value)}
          />
          <Button disabled={token === null} onClick={() => token && onAnswer(question.id, token)}>
            {t("question.custom.use")}
          </Button>
          {customInvalid && (
            <span id={`${customId}-error`} className="question__invalid">
              {t(invalidCustomKey(question.id))}
            </span>
          )}
          {customAnswer !== null && (
            <span className="question__chosen">{t("question.custom.chosen", { value: customAnswer })}</span>
          )}
        </div>
      )}
    </fieldset>
  );
}
