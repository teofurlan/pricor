import { useId, useState, type FormEvent } from "react";
import type { ComparedLine, ComparisonUnit, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { decimalMark } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";
import { parseQuantity, roundedCost } from "./figures";
import { UNITS } from "./units";

interface Props {
  line: ComparedLine;
  busy: boolean;
  error: string | null;
  onSave(presentation: Presentation): void;
  onCancel(): void;
}

/** What the store buys from a supplier: how much its cost covers, and whether it is the same product. */
export function CoverageForm({ line, busy, error, onSave, onCancel }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const { presentation, cost } = line;
  const [quantity, setQuantity] = useState(presentation.quantity.replace(".", decimalMark(language)));
  const [unit, setUnit] = useState<ComparisonUnit>(presentation.unit);
  const [equivalent, setEquivalent] = useState(presentation.equivalent);
  const check = parseQuantity(quantity);
  // The user confirms what the list says now, not what it said the last time.
  const description = cost?.description ?? presentation.description;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (check === "valid") onSave({ ...presentation, description, quantity: quantity.trim(), unit, equivalent });
  }

  return (
    <form className="supplier-panel" aria-label={t("comparison.units.title")} onSubmit={submit}>
      <p className="supplier-panel__intro">
        {cost
          ? t("comparison.units.intro", {
              description,
              cost: roundedCost(cost.unit_cost_net, language),
              currency: cost.currency,
            })
          : description}
      </p>
      <div className="compared-coverage">
        <div className="compared-field">
          <label htmlFor={`${id}-quantity`}>{t("comparison.units.quantity")}</label>
          <input
            id={`${id}-quantity`}
            inputMode="decimal"
            autoComplete="off"
            autoFocus
            maxLength={12}
            value={quantity}
            aria-invalid={check !== "valid"}
            aria-describedby={check === "valid" ? undefined : `${id}-issue`}
            onChange={(event) => setQuantity(event.target.value)}
          />
        </div>
        <div className="compared-field">
          <label htmlFor={`${id}-unit`}>{t("comparison.units.unit")}</label>
          <select id={`${id}-unit`} value={unit} onChange={(event) => setUnit(event.target.value as ComparisonUnit)}>
            {UNITS.map((value) => <option key={value} value={value}>{t(`comparison.unitName.${value}`)}</option>)}
          </select>
        </div>
      </div>
      {check !== "valid" && (
        <p id={`${id}-issue`} className="output-format__issue">
          {check === "ambiguous"
            ? t("comparison.units.ambiguous", {
                thousands: quantity.trim().replace(/[.,]/, ""),
                typed: quantity.trim(),
              })
            : t("comparison.units.invalid")}
        </p>
      )}
      <label className="compared-equivalent">
        <input type="checkbox" checked={equivalent} onChange={(event) => setEquivalent(event.target.checked)} />
        {t("comparison.units.equivalent")}
      </label>
      {error && <p role="alert" className="output-format__issue">{error}</p>}
      <div className="actions">
        <Button variant="primary" type="submit" loading={busy} disabled={busy || check !== "valid"}>
          {t("comparison.units.confirm")}
        </Button>
        <Button disabled={busy} onClick={onCancel}>{t("memory.cancel")}</Button>
      </div>
    </form>
  );
}
