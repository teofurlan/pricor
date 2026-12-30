import { useId, useRef } from "react";
import type { ComparisonUnit } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { parseQuantity } from "./figures";
import { UNITS } from "./units";

/** How much a cost covers, as typed. */
export interface Coverage {
  quantity: string;
  unit: ComparisonUnit;
}

interface Props {
  value: Coverage;
  autoFocus?: boolean;
  onChange(value: Coverage): void;
}

export function CoverageFields({ value, autoFocus = false, onChange }: Props) {
  const { t } = useI18n();
  const id = useId();
  const quantityRef = useRef<HTMLInputElement>(null);
  const typed = value.quantity.trim();
  const check = parseQuantity(typed);

  return (
    <>
      <div className="compared-coverage">
        <div className="compared-field">
          <label htmlFor={`${id}-quantity`}>{t("comparison.units.quantity")}</label>
          <input
            ref={quantityRef}
            id={`${id}-quantity`}
            inputMode="decimal"
            autoComplete="off"
            autoFocus={autoFocus}
            maxLength={12}
            value={value.quantity}
            aria-invalid={typed !== "" && check !== "valid"}
            aria-describedby={check === "valid" ? undefined : `${id}-issue`}
            onChange={(event) => onChange({ ...value, quantity: event.target.value })}
          />
        </div>
        <div className="compared-field">
          <label htmlFor={`${id}-unit`}>{t("comparison.units.unit")}</label>
          <select id={`${id}-unit`} value={value.unit} onChange={(event) => onChange({ ...value, unit: event.target.value as ComparisonUnit })}>
            {UNITS.map((unit) => <option key={unit} value={unit}>{t(`comparison.unitName.${unit}`)}</option>)}
          </select>
        </div>
      </div>
      {typed === "" ? (
        <div className="compared-blank">
          <p id={`${id}-issue`}>{t("comparison.units.blank")}</p>
          <Button
            className="button--action"
            onClick={() => {
              onChange({ quantity: "1", unit: "piece" });
              quantityRef.current?.focus(); // this key goes away once there is a number
            }}
          >
            {t("comparison.units.one")}
          </Button>
        </div>
      ) : check !== "valid" && (
        <p id={`${id}-issue`} className="output-format__issue">
          {check === "ambiguous"
            ? t("comparison.units.ambiguous", { thousands: typed.replace(/[.,]/, ""), typed })
            : t("comparison.units.invalid")}
        </p>
      )}
    </>
  );
}
