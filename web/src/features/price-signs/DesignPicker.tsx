import { useId, useState, type CSSProperties } from "react";
import { useI18n } from "../../shared/i18n";
import { LAYOUTS, PRESET_COLORS, type Design } from "./design";

export function DesignPicker({ design, onChange }: { design: Design; onChange(design: Design): void }) {
  const { t } = useI18n();
  const id = useId();
  // Kept while a preset is chosen, so coming back to "other" restores the picked colour.
  const [custom, setCustom] = useState<`#${string}`>("#0a5cc2");
  const isCustom = design.color.startsWith("#");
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
        {PRESET_COLORS.map((color) => (
          <label key={color} className="signs-choice">
            <input type="radio" name={`${id}-color`} checked={design.color === color} onChange={() => onChange({ ...design, color })} />
            <span className="signs-swatch" data-color={color} aria-hidden="true" />
            <span>{t(`signs.color.${color}`)}</span>
          </label>
        ))}
        <span className="signs-choice signs-choice--custom">
          <label className="signs-choice">
            <input type="radio" name={`${id}-color`} checked={isCustom} onChange={() => onChange({ ...design, color: custom })} />
            <span>{t("signs.color.custom")}</span>
          </label>
          <input
            type="color"
            className="signs-picker"
            aria-label={t("signs.color.pick")}
            value={custom}
            onChange={(event) => {
              const color = event.target.value as `#${string}`;
              setCustom(color);
              onChange({ ...design, color });
            }}
          />
        </span>
      </fieldset>
    </div>
  );
}
