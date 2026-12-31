import { useId, type FormEvent, type ReactNode } from "react";
import type { Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";
import { CoverageFields, type Coverage } from "./CoverageFields";
import { FoundRow } from "./FoundRow";
import { isCovered, toPresentation, type Pick } from "./picks";

export const NAME_LENGTH = 200;

interface Props {
  picks: Pick[];
  /** A new product needs a name and two suppliers. */
  isNew: boolean;
  name: string;
  busy: boolean;
  error: string | null;
  saveLabel: string;
  /** Another key in the place of the one that saves, when saving cannot work. */
  instead?: ReactNode;
  /** Keys after the one that saves. */
  children?: ReactNode;
  onName(name: string): void;
  onCoverage(pick: Pick, coverage: Coverage): void;
  onSave(name: string, presentations: Presentation[]): void;
}

/** The last step before saving: what each cost covers, the name, and the only key that saves. */
export function ConfirmPicks({
  picks, isNew, name, busy, error, saveLabel, instead, children, onName, onCoverage, onSave,
}: Props) {
  const { t } = useI18n();
  const id = useId();
  const uncovered = picks.find((item) => !isCovered(item));
  const missing = picks.length < (isNew ? 2 : 1)
    ? t(isNew ? "comparison.add.missing.supplier" : "comparison.add.missing.row")
    : uncovered
      ? t("comparison.add.missing.units", { supplier: uncovered.row.supplier })
      : isNew && name.trim() === ""
        ? t("comparison.add.missing.name")
        : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (missing === null && !busy && !instead) onSave(name.trim(), picks.map(toPresentation));
  }

  return (
    <form className="add-product__step" aria-labelledby={`${id}-confirm`} onSubmit={submit}>
      <h3 id={`${id}-confirm`}>{t("comparison.add.confirm")}</h3>
      {picks.length > 0 && <p className="add-product__hint">{t("comparison.add.confirmHint")}</p>}
      {picks.map((item) => (
        <div key={item.row.supplier} className="picked-row" role="group" aria-label={item.row.supplier}>
          <h4 className="picked-row__supplier">
            {item.row.supplier} {item.equivalent && <Badge>{t("comparison.label.equivalent")}</Badge>}
          </h4>
          <FoundRow row={item.row} supplierNamed />
          <div className="picked-row__units">
            <CoverageFields
              value={{ quantity: item.quantity, unit: item.unit }}
              onChange={(coverage) => onCoverage(item, coverage)}
            />
          </div>
        </div>
      ))}
      {isNew && (
        <div className="compared-field add-product__name">
          <label htmlFor={`${id}-name`}>{t("comparison.add.name")}</label>
          <input
            id={`${id}-name`}
            autoComplete="off"
            maxLength={NAME_LENGTH}
            value={name}
            onChange={(event) => onName(event.target.value)}
          />
        </div>
      )}
      {error && <p role="alert" className="output-format__issue">{error}</p>}
      {missing && <p id={`${id}-missing`} className="add-product__hint">{missing}</p>}
      <div className="actions">
        {instead || (
          <Button
            variant="primary"
            type="submit"
            loading={busy}
            disabled={busy || missing !== null}
            aria-describedby={missing ? `${id}-missing` : undefined}
          >
            {saveLabel}
          </Button>
        )}
        {children}
      </div>
    </form>
  );
}
