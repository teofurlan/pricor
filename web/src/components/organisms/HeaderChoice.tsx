import { useState } from "react";
import type { HeaderCandidate } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { usePendingAction } from "../../shared/ui/atoms/usePendingAction";

interface Props {
  candidates: HeaderCandidate[];
  busy: boolean;
  onChoose(rowIndex: number | null): void;
}

/** The profiler could not settle which row holds the column names: the user decides. */
export function HeaderChoice({ candidates, busy, onChoose }: Props) {
  const { t } = useI18n();
  const pending = usePendingAction<"use" | "none">(busy);
  const [chosen, setChosen] = useState<number | null>(null);
  if (candidates.length === 0) {
    return (
      <div className="stack">
        <p className="lede">{t("header.noneFound")}</p>
        <div className="actions">
          <Button variant="primary" disabled={busy} loading={pending.isLoading("none")} onClick={() => { pending.mark("none"); onChoose(null); }}>
            {t("header.continueWithout")}
          </Button>
        </div>
      </div>
    );
  }
  return (
    <div className="stack">
      <p className="lede">{t("header.lede")}</p>
      <div className="choices" role="radiogroup" aria-label={t("header.title")}>
        {candidates.map((candidate) => (
          <label key={candidate.row_index} className="choice choice--row">
            <input
              type="radio"
              name="header-row"
              checked={chosen === candidate.row_index}
              onChange={() => setChosen(candidate.row_index)}
            />
            <span className="choice__label">
              <strong>{t("header.row", { row: candidate.file_row })}</strong>
              <span className="choice__cells">{candidate.cells.filter((cell) => cell.trim() !== "").join(", ")}</span>
            </span>
          </label>
        ))}
      </div>
      <div className="actions">
        <Button variant="primary" disabled={busy || chosen === null} loading={pending.isLoading("use")} onClick={() => { if (chosen === null) return; pending.mark("use"); onChoose(chosen); }}>
          {t("header.use")}
        </Button>
        <Button className="button--decline" disabled={busy} loading={pending.isLoading("none")} onClick={() => { pending.mark("none"); onChoose(null); }}>
          {t("header.none")}
        </Button>
      </div>
    </div>
  );
}
