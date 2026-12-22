import { useId, type CSSProperties } from "react";
import { useI18n } from "../../shared/i18n";
import { LAYOUTS, type Design, type SignColor } from "./design";

const COLORS: readonly SignColor[] = ["red", "black"];

export function DesignPicker({ design, onChange }: { design: Design; onChange(design: Design): void }) {
  const { t } = useI18n();
  const id = useId();
  return (
    <div className="signs-design">
      <fieldset className="signs-choices">
        <legend className="signs-label">{t("signs.design.size")}</legend>
        {LAYOUTS.map((layout) => (
          <label key={layout.id} className="signs-choice">
            <input type="radio" name={`${id}-layout`} checked={design.layout.id === layout.id} onChange={() => onChange({ ...design, layout })} />
            <span className="signs-mini" style={{ "--columns": layout.columns } as CSSProperties} aria-hidden="true">
              {Array.from({ length: layout.columns * layout.rows }, (_, i) => <i key={i} />)}
            </span>
            <span>{t(`signs.layout.${layout.id}`)}</span>
          </label>
        ))}
      </fieldset>
      <div className="signs-field">
        <label className="signs-label" htmlFor={`${id}-band`}>{t("signs.design.band")}</label>
        <input
          id={`${id}-band`}
          className="signs-control"
          maxLength={24}
          value={design.band}
          aria-describedby={`${id}-band-hint`}
          onChange={(event) => onChange({ ...design, band: event.target.value })}
        />
        <p id={`${id}-band-hint`} className="signs-hint">{t("signs.design.bandHint")}</p>
      </div>
      <fieldset className="signs-choices signs-choices--inline">
        <legend className="signs-label">{t("signs.design.color")}</legend>
        {COLORS.map((color) => (
          <label key={color} className="signs-choice">
            <input type="radio" name={`${id}-color`} checked={design.color === color} onChange={() => onChange({ ...design, color })} />
            <span className="signs-swatch" data-color={color} aria-hidden="true" />
            <span>{t(`signs.color.${color}`)}</span>
          </label>
        ))}
      </fieldset>
    </div>
  );
}
