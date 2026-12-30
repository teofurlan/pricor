import type { FoundProduct } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { sameRow, type Pick } from "./picks";

interface Props {
  row: FoundProduct;
  picks: Pick[];
  busy: boolean;
  describedBy: string;
  /** With null, the row is taken back. */
  onPick(row: FoundProduct, equivalent: boolean | null): void;
}

/** The user's answer about a row: the same product or an equivalent. Neither is chosen beforehand. */
export function PickKeys({ row, picks, busy, describedBy, onPick }: Props) {
  const { t } = useI18n();
  const picked = picks.find((pick) => sameRow(pick.row, row));
  return (
    <div className="found-row__keys">
      {[false, true].map((equivalent) => {
        const pressed = picked?.equivalent === equivalent;
        return (
          <Button
            key={String(equivalent)}
            className="button--action"
            aria-pressed={pressed}
            aria-describedby={describedBy}
            disabled={busy}
            onClick={() => onPick(row, pressed ? null : equivalent)}
          >
            {pressed && (
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="m5 12.5 4.5 4.5L19 7.5" />
              </svg>
            )}
            {t(equivalent ? "comparison.add.equivalent" : "comparison.add.same")}
          </Button>
        );
      })}
    </div>
  );
}
