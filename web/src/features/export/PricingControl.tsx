import { useId } from "react";
import type { Language, OutputPricing, RoundUpStep } from "../../shared/api/types";
import { decimalMark, formatDecimalText } from "../../shared/lib/decimalText";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";

const STEPS: readonly RoundUpStep[] = [1, 10, 50, 100];
const PERCENT = /^\d+(?:[.,]\d{1,4})?$/;
const MAX_MARKUP = 1000;
const MAX_VAT = 100;
/** The general VAT rate in Argentina, what the option starts from. */
const DEFAULT_VAT = "21";
/** The cost the live example prices; a round figure so the markup reads straight off the result. */
const EXAMPLE_COST_CENTS = 10000;

/** The percentage the user typed as a number, or null when it is empty or out of range. */
function parsePercent(text: string, max: number): number | null {
  const trimmed = text.trim();
  if (!PERCENT.test(trimmed)) return null;
  const value = Number(trimmed.replace(",", "."));
  return value > 0 && value <= max ? value : null;
}

export const parseMarkup = (text: string) => parsePercent(text, MAX_MARKUP);
export const parseVat = (text: string) => parsePercent(text, MAX_VAT);

/**
 * Whole cents of `EXAMPLE_COST_CENTS` plus the markup and then VAT, rounded once at the end like the
 * server does: UP to a multiple of `step` when set. Percentages have at most 4 decimals, so the
 * scaled product is an exact integer.
 */
export function examplePriceCents(markup: number, step: RoundUpStep | null, vat: number | null = null): number {
  const scale = 1_000_000;
  const factor = (percent: number) => scale + Math.round(percent * 10_000);
  const scaled = factor(markup) * factor(vat ?? 0);
  const cent = (scale * scale) / EXAMPLE_COST_CENTS;
  if (step === null) return Math.round(scaled / cent);
  const unit = step * 100;
  return Math.ceil(scaled / (cent * unit)) * unit;
}

function money(cents: number, language: Language): string {
  return `$${formatDecimalText(`${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`, language)}`;
}

export function percentText(percent: string | null, language: Language): string {
  return percent === null ? "" : percent.replace(".", decimalMark(language));
}

/** What the user is editing: the markup exactly as typed, the round-up step and the VAT option. */
export interface PricingDraft {
  markup: string;
  step: RoundUpStep | null;
  /** The VAT rate exactly as typed; null while VAT is not added. */
  vat: string | null;
}

/** The pricing as the server stores it, ready to send. */
export type PricingChange = OutputPricing;

export const NO_PRICING: OutputPricing = { markup_percent: null, round_up_to: null, vat_percent: null };

/** The draft a stored pricing starts from. */
export function draftFrom(pricing: OutputPricing, language: Language): PricingDraft {
  return {
    markup: percentText(pricing.markup_percent, language),
    step: pricing.round_up_to,
    vat: pricing.vat_percent === null ? null : percentText(pricing.vat_percent, language),
  };
}

/** What the draft means: a markup left empty clears it, and the round-up and VAT go with it. */
export function pricingOf(draft: PricingDraft): PricingChange {
  if (draft.markup.trim() === "") return NO_PRICING;
  return { markup_percent: draft.markup.trim(), round_up_to: draft.step, vat_percent: draft.vat === null ? null : draft.vat.trim() };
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
  /** Removes the stored markup at once, and the round-up and VAT with it. */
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
  const vatText = empty ? null : draft.vat;
  const vat = vatText === null ? null : parseVat(vatText);
  const vatInvalid = vatText !== null && vat === null;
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
      <div className="check">
        <input
          id={`${id}-vat`}
          type="checkbox"
          checked={vatText !== null}
          disabled={empty}
          aria-describedby={`${id}-vat-hint`}
          onChange={(event) => onDraft({ ...draft, vat: event.target.checked ? DEFAULT_VAT : null })}
        />
        <div>
          <label className="check__label" htmlFor={`${id}-vat`}>{t("pricing.vat")}</label>
          <span id={`${id}-vat-hint`} className="field__hint">{t("pricing.vatHint")}</span>
        </div>
      </div>
      {vatText !== null && (
        <div className="output-format__field pricing__vat">
          <label className="output-format__field-label" htmlFor={`${id}-vat-rate`}>{t("pricing.vatRate")}</label>
          <input
            id={`${id}-vat-rate`}
            inputMode="decimal"
            autoComplete="off"
            maxLength={8}
            value={vatText}
            aria-invalid={vatInvalid}
            aria-describedby={vatInvalid ? `${id}-vat-error` : exampleId}
            onChange={(event) => onDraft({ ...draft, vat: event.target.value })}
          />
          {vatInvalid && <p id={`${id}-vat-error`} className="output-format__issue">{t("pricing.error.vat")}</p>}
        </div>
      )}
      <p id={exampleId} className="pricing__example" aria-live="polite">
        {value === null || vatInvalid
          ? t("pricing.exampleEmpty")
          : t(vat === null ? "pricing.example" : "pricing.exampleVat", { cost: money(EXAMPLE_COST_CENTS, language), price: money(examplePriceCents(value, effectiveStep, vat), language) })}
      </p>
      {stored && (
        <div className="actions">
          <Button variant="link" className="button--danger" onClick={onClear}>{t("pricing.clear")}</Button>
        </div>
      )}
    </fieldset>
  );
}
