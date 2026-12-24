import { useId, useState, type ReactNode } from "react";
import { useI18n } from "../../i18n";
import { formatInteger } from "../../lib/decimalText";
import { Button } from "../atoms/Button";

const ROW_LIMIT = 50;
const BATCH_STEP = 100;
const SHOW_ALL_CAP = 200;

/** A titled table that starts with its first rows and shows more on request. */
export function LimitedSection({
  title,
  lede,
  count,
  tools,
  children,
}: {
  title: string;
  lede?: string;
  count: number;
  /** Actions on the whole table, shown before it. */
  tools?: ReactNode;
  children(visible: number): ReactNode;
}) {
  const { t, language } = useI18n();
  const headingId = useId();
  const [limit, setLimit] = useState(ROW_LIMIT);
  const visible = Math.min(count, limit);
  const remaining = count - visible;
  const nextStep = count <= SHOW_ALL_CAP ? remaining : Math.min(BATCH_STEP, remaining);
  return (
    <section className="stack report__section" aria-labelledby={headingId}>
      <h3 id={headingId} className="subtitle">
        {title}
      </h3>
      {lede && <p className="hint">{lede}</p>}
      {tools && <div className="actions">{tools}</div>}
      <div className="table-wrap">{children(visible)}</div>
      {remaining > 0 && (
        <div className="actions">
          <Button onClick={() => setLimit((current) => current + nextStep)}>
            {count <= SHOW_ALL_CAP
              ? t("report.showAll", { count: formatInteger(count, language) })
              : t("report.showMore", { count: formatInteger(nextStep, language), remaining: formatInteger(remaining, language) })}
          </Button>
        </div>
      )}
    </section>
  );
}
