import { useId } from "react";
import { useI18n } from "../../shared/i18n";
import { useCsvDelimiter, type CsvDelimiter } from "../../shared/lib/csvDelimiter";

const OPTIONS: { value: CsvDelimiter; label: "csvDelimiter.comma" | "csvDelimiter.semicolon"; mark: string }[] = [
  { value: "comma", label: "csvDelimiter.comma", mark: "," },
  { value: "semicolon", label: "csvDelimiter.semicolon", mark: ";" },
];

/** Which separator the CSV downloads use; remembered in the browser and shared by every download. */
export function CsvDelimiterControl() {
  const { t } = useI18n();
  const [delimiter, setDelimiter] = useCsvDelimiter();
  const name = useId();
  return (
    <div className="csv-delimiter" role="radiogroup" aria-label={t("csvDelimiter.label")}>
      <span className="csv-delimiter__label" aria-hidden="true">{t("csvDelimiter.label")}</span>
      {OPTIONS.map((option) => (
        <label key={option.value} className="csv-delimiter__option">
          <input
            className="csv-delimiter__input"
            type="radio"
            name={name}
            checked={delimiter === option.value}
            aria-label={t(option.label)}
            onChange={() => setDelimiter(option.value)}
          />
          <span className="csv-delimiter__key" aria-hidden="true">{option.mark}</span>
        </label>
      ))}
    </div>
  );
}
