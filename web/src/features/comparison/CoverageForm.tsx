import { useState, type FormEvent } from "react";
import type { ComparedLine, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { decimalMark } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";
import { CoverageFields, type Coverage } from "./CoverageFields";
import { parseQuantity, roundedCost } from "./figures";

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
  const { presentation, cost } = line;
  const [coverage, setCoverage] = useState<Coverage>({
    quantity: presentation.quantity.replace(".", decimalMark(language)),
    unit: presentation.unit,
  });
  const [equivalent, setEquivalent] = useState(presentation.equivalent);
  const valid = parseQuantity(coverage.quantity) === "valid";
  // The user confirms what the list says now, not what it said the last time.
  const description = cost?.description ?? presentation.description;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) onSave({ ...presentation, description, quantity: coverage.quantity.trim(), unit: coverage.unit, equivalent });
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
      <CoverageFields value={coverage} autoFocus onChange={setCoverage} />
      <label className="compared-equivalent">
        <input type="checkbox" checked={equivalent} onChange={(event) => setEquivalent(event.target.checked)} />
        {t("comparison.units.equivalent")}
      </label>
      {error && <p role="alert" className="output-format__issue">{error}</p>}
      <div className="actions">
        <Button variant="primary" type="submit" loading={busy} disabled={busy || !valid}>
          {t("comparison.units.confirm")}
        </Button>
        <Button disabled={busy} onClick={onCancel}>{t("memory.cancel")}</Button>
      </div>
    </form>
  );
}
