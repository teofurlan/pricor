import { useId, useState, type FormEvent } from "react";
import type { ComparisonRate, ComparisonRateChoice } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { formatDate } from "../../shared/lib/date";
import { formatDecimalText } from "../../shared/lib/decimalText";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";

const MARKET_TYPES = ["oficial", "blue", "bolsa", "contadoconliqui", "mayorista", "cripto", "tarjeta"];
const MANUAL = "manual";
const SIDES = ["venta", "compra"] as const;

interface Props {
  rate: ComparisonRate;
  busy: boolean;
  error: string | null;
  /** Resolves to whether the table could be read with that rate. */
  onChange(choice: ComparisonRateChoice): Promise<boolean>;
}

/** The one rate that converts every cost of the table, where it comes from, and a way to change it. */
export function ExchangeRate({ rate, busy, error, onChange }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [type, setType] = useState(rate.rate_type);
  const [side, setSide] = useState(rate.side);
  const [typed, setTyped] = useState("");
  const { snapshot } = rate;
  const manual = type === MANUAL;

  const typeName = (value: string) => t(`comparison.rate.type.${value}` as TextKey);
  const sideName = (value: "compra" | "venta") => t(`comparison.rate.side.${value}`);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const done = await onChange(manual ? { rate: typed.trim() } : { rate_type: type, side });
    if (done) setOpen(false);
  }

  return (
    <section className="compared-rate" aria-label={t("comparison.rate.title")}>
      <div className="compared-rate__line">
        {snapshot ? (
          <p className="compared-rate__text">
            <strong>
              {t("fx.rateLine", { from: rate.from, to: rate.to, rate: formatDecimalText(snapshot.rate, language) })}
            </strong>
            <span>
              {snapshot.source === MANUAL
                ? t("comparison.rate.manual")
                : t("comparison.rate.detail", {
                    type: typeName(snapshot.rate_type),
                    side: sideName(snapshot.side),
                    date: formatDate(snapshot.quoted_at),
                  })}
            </span>
            {snapshot.stale && <Badge tone="pending">{t("comparison.rate.stale")}</Badge>}
          </p>
        ) : (
          <p className="compared-rate__text">{t("comparison.rate.missing", { from: rate.from })}</p>
        )}
        <Button
          className="button--action"
          aria-expanded={open}
          aria-controls={`${id}-form`}
          disabled={busy}
          onClick={() => setOpen((shown) => !shown)}
        >
          {t("comparison.rate.change")}
        </Button>
      </div>
      {open && (
        <form id={`${id}-form`} className="compared-rate__form" onSubmit={(event) => void submit(event)}>
          <div className="compared-field">
            <label htmlFor={`${id}-type`}>{t("comparison.rate.type")}</label>
            <select id={`${id}-type`} autoFocus value={type} onChange={(event) => setType(event.target.value)}>
              {[...MARKET_TYPES, MANUAL].map((value) => (
                <option key={value} value={value}>{typeName(value)}</option>
              ))}
            </select>
          </div>
          {manual ? (
            <div className="compared-field">
              <label htmlFor={`${id}-value`}>{t("comparison.rate.value", { from: rate.from, to: rate.to })}</label>
              <input
                id={`${id}-value`}
                inputMode="decimal"
                autoComplete="off"
                maxLength={20}
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
              />
            </div>
          ) : (
            <div className="compared-field">
              <label htmlFor={`${id}-side`}>{t("comparison.rate.side")}</label>
              <select id={`${id}-side`} value={side} onChange={(event) => setSide(event.target.value as typeof side)}>
                {SIDES.map((value) => <option key={value} value={value}>{sideName(value)}</option>)}
              </select>
            </div>
          )}
          <div className="actions">
            <Button variant="primary" type="submit" loading={busy} disabled={busy || (manual && typed.trim() === "")}>
              {t("comparison.rate.use")}
            </Button>
            <Button disabled={busy} onClick={() => setOpen(false)}>{t("memory.cancel")}</Button>
          </div>
          <p className="field__hint">{t("comparison.rate.hint")}</p>
          {error && <p role="alert" className="output-format__issue">{error}</p>}
        </form>
      )}
    </section>
  );
}
