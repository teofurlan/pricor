import { useId } from "react";
import type { Language, OutputPricing, RoundUpStep } from "../../shared/api/types";
import { decimalMark, formatDecimalText } from "../../shared/lib/decimalText";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";

const STEPS: readonly RoundUpStep[] = [1, 10, 50, 100];
const MARKUP = /^\d+(?:[.,]\d{1,4})?$/;
const MAX_MARKUP = 1000;
/** The cost the live example prices; a round figure so the markup reads straight off the result. */
const EXAMPLE_COST_CENTS = 10000;

/** The markup the user typed as a number, or null when it is empty or not a percentage in range. */
export function parseMarkup(text: string): number | null {
  const trimmed = text.trim();
  if (!MARKUP.test(trimmed)) return null;
  const value = Number(trimmed.replace(",", "."));
  return value > 0 && value <= MAX_MARKUP ? value : null;
}

/** Whole cents of `EXAMPLE_COST_CENTS` plus the markup, rounded UP to a multiple of `step` when set. */
export function examplePriceCents(markup: number, step: RoundUpStep | null): number {
  const cents = EXAMPLE_COST_CENTS + Math.round(markup * 100);
  if (step === null) return cents;
  const unit = step * 100;
  return Math.ceil(cents / unit) * unit;
}

function money(cents: number, language: Language): string {
  return `$${formatDecimalText(`${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`, language)}`;
}

export function markupText(markup: string | null, language: Language): string {
  return markup === null ? "" : markup.replace(".", decimalMark(language));
}

/** What the user is editing: the markup exactly as typed, and the round-up step. */
export interface PricingDraft {
  markup: string;
  step: RoundUpStep | null;
}

/** The pricing as the server stores it, ready to send. */
export interface PricingChange {
  markup_percent: string | null;
  round_up_to: RoundUpStep | null;
}

/** The draft a stored pricing starts from. */
export function draftFrom(pricing: OutputPricing, language: Language): PricingDraft {
  return { markup: markupText(pricing.markup_percent, language), step: pricing.round_up_to };
}

/** What the draft means: a markup left empty clears it, and the round-up goes with it. */
export function pricingOf(draft: PricingDraft): PricingChange {
  const empty = draft.markup.trim() === "";
  return { markup_percent: empty ? null : draft.markup.trim(), round_up_to: empty ? null : draft.step };
}

interface Props {
  /** The draft being edited; the panel owns it and saves it with the columns. */
  draft: PricingDraft;
  onDraft(draft: PricingDraft): void;
  /** A markup is stored now, so it can be removed. */
  stored: boolean;
  busy: boolean;
  /** No output format is saved yet, so there is nowhere to store a markup: shown but unusable. */
  locked?: boolean;
  /** Removes the stored markup at once, and the round-up with it. */
  onClear(): void;
}

/**
 * The optional store-wide markup on net cost. It only matters once a column takes the selling
 * price from it, so it stays quiet: one line of input, one line of example.
 */
export function PricingControl({ draft, onDraft, stored, busy, locked = false, onClear }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const { markup } = draft;
  const empty = markup.trim() === "";
  const value = parseMarkup(markup);
  const invalid = !empty && value === null;
  const effectiveStep = empty ? null : draft.step;
  const errorId = `${id}-error`;
  const exampleId = `${id}-example`;
  const lockedId = `${id}-locked`;

  return (
    <fieldset
      className={locked ? "pricing pricing--locked" : "pricing"}
      disabled={busy || locked}
      aria-describedby={locked ? lockedId : undefined}
    >
      <legend className="pricing__legend">{t("pricing.title")}</legend>
      <p className="hint">{t("pricing.hint")}</p>
      {locked && <p id={lockedId} className="pricing__locked">{t("pricing.locked")}</p>}
      <div className="pricing__row">
        <div className="output-format__field">
          <label className="output-format__field-label" htmlFor={`${id}-markup`}>{t("pricing.markup")}</label>
          <input
            id={`${id}-markup`}
            className="pricing__markup"
            inputMode="decimal"
            autoComplete="off"
            maxLength={9}
            placeholder={t("pricing.markupPlaceholder")}
            value={markup}
            aria-invalid={invalid}
            aria-describedby={invalid ? errorId : exampleId}
            onChange={(event) => onDraft({ ...draft, markup: event.target.value })}
          />
        </div>
        <div className="output-format__field">
          <label className="output-format__field-label" htmlFor={`${id}-round`}>{t("pricing.round")}</label>
          <select
            id={`${id}-round`}
            value={effectiveStep === null ? "" : String(effectiveStep)}
            disabled={empty}
            onChange={(event) => onDraft({ ...draft, step: event.target.value === "" ? null : (Number(event.target.value) as RoundUpStep) })}
          >
            <option value="">{t("pricing.round.none")}</option>
            {STEPS.map((option) => <option key={option} value={option}>{`$${option}`}</option>)}
          </select>
        </div>
      </div>
      {invalid && <p id={errorId} className="output-format__issue">{t("pricing.error.markup")}</p>}
      <p id={exampleId} className="pricing__example" aria-live="polite">
        {value === null
          ? t("pricing.exampleEmpty")
          : t("pricing.example", { cost: money(EXAMPLE_COST_CENTS, language), price: money(examplePriceCents(value, effectiveStep), language) })}
      </p>
      {stored && (
        <div className="actions">
          <Button variant="link" className="button--danger" onClick={onClear}>{t("pricing.clear")}</Button>
        </div>
      )}
    </fieldset>
  );
}
