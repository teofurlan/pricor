import type { ButtonHTMLAttributes } from "react";
import { useI18n } from "../../shared/i18n";

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** The column this handle moves. */
  label: string;
  describedBy: string;
}

/** The grip of a column row, driven by `useColumnReorder`. */
export function ReorderHandle({ label, describedBy, ...props }: Props) {
  const { t } = useI18n();
  return (
    <button type="button" className="output-format__handle" aria-label={t("format.reorder.handle", { name: label })} aria-describedby={describedBy} {...props}>
      <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
        {[3, 8, 13].map((y) => <g key={y}><circle cx="5.5" cy={y} r="1.4" /><circle cx="10.5" cy={y} r="1.4" /></g>)}
      </svg>
    </button>
  );
}
