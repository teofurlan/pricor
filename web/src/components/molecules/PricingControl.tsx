import { useId, useState } from "react";
import type { Language, OutputPricing, RoundUpStep } from "../../api/types";
import { decimalMark, formatDecimalText } from "../../lib/decimalText";
import { useI18n } from "../../i18n";
import { Button } from "../atoms/Button";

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

function markupText(markup: string | null, language: Language): string {
  return markup === null ? "" : markup.replace(".", decimalMark(language));
}

interface Props {
  /** What the server stores now. */
  pricing: OutputPricing;
  busy: boolean;
  /** No output format is saved yet, so there is nowhere to store a markup: shown but unusable. */
  locked?: boolean;
  /** Saves the markup as the user typed it; null clears it, and the round-up goes with it. */
  onSave(pricing: { markup_percent: string | null; round_up_to: RoundUpStep | null }): void;
}

/**
 * The optional store-wide markup on net cost. It only matters once a column takes the selling
 * price from it, so it stays quiet: one line of input, one line of example.
 */
export function PricingControl({ pricing, busy, locked = false, onSave }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const [markup, setMarkup] = useState(() => markupText(pricing.markup_percent, language));
  const [step, setStep] = useState<RoundUpStep | null>(pricing.round_up_to);
  // A pricing change that came from the server replaces the draft.
  const [shown, setShown] = useState(pricing);
  if (pricing !== shown) {
    setShown(pricing);
    setMarkup(markupText(pricing.markup_percent, language));
    setStep(pricing.round_up_to);
  }

  const empty = markup.trim() === "";
  const value = parseMarkup(markup);
  const invalid = !empty && value === null;
  const effectiveStep = empty ? null : step;
  const saved = markupText(pricing.markup_percent, language);
  const changed = markup.trim() !== saved || effectiveStep !== pricing.round_up_to;
  const canSave = !busy && !locked && !invalid && changed;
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
            onChange={(event) => setMarkup(event.target.value)}
          />
        </div>
        <div className="output-format__field">
          <label className="output-format__field-label" htmlFor={`${id}-round`}>{t("pricing.round")}</label>
          <select
            id={`${id}-round`}
            value={effectiveStep === null ? "" : String(effectiveStep)}
            disabled={empty}
            onChange={(event) => setStep(event.target.value === "" ? null : (Number(event.target.value) as RoundUpStep))}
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
      <div className="actions">
        <Button
          variant="primary"
          disabled={!canSave}
          onClick={() => onSave({ markup_percent: empty ? null : markup.trim(), round_up_to: effectiveStep })}
        >
          {t("pricing.save")}
        </Button>
        {pricing.markup_percent !== null && (
          <Button variant="link" className="button--danger" onClick={() => onSave({ markup_percent: null, round_up_to: null })}>
            {t("pricing.clear")}
          </Button>
        )}
      </div>
    </fieldset>
  );
}
