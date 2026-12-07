import { useId } from "react";
import type { FileStyle } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";

interface Props {
  /** The choice being edited; the panel owns it and saves it with the columns. */
  value: FileStyle;
  onChange(value: FileStyle): void;
  /** The uploaded .xlsx/.xlsm template carried a style that can be copied. */
  templateAvailable: boolean;
  busy: boolean;
}

/**
 * How the XLSX file looks: Pricor's own style, or the one captured from the user's template.
 * Quiet like the selling-price section: a legend, one line of help and two radio options.
 */
export function FileStyleControl({ value, onChange, templateAvailable, busy }: Props) {
  const { t } = useI18n();
  const id = useId();
  const reasonId = `${id}-reason`;
  return (
    <fieldset className="file-style" disabled={busy}>
      <legend className="file-style__legend">{t("fileStyle.title")}</legend>
      <p className="hint">{t("fileStyle.hint")}</p>
      <div className="file-style__options" role="radiogroup" aria-label={t("fileStyle.title")}>
        <label className="file-style__option">
          <input type="radio" name={id} checked={value === "standard"} onChange={() => onChange("standard")} />
          <span>{t("fileStyle.standard")}</span>
        </label>
        <label className="file-style__option">
          <input
            type="radio"
            name={id}
            checked={value === "template"}
            disabled={!templateAvailable}
            aria-describedby={templateAvailable ? undefined : reasonId}
            onChange={() => onChange("template")}
          />
          <span>{t("fileStyle.template")}</span>
        </label>
      </div>
      {!templateAvailable && <p id={reasonId} className="file-style__reason">{t("fileStyle.templateUnavailable")}</p>}
    </fieldset>
  );
}
