import { useId } from "react";
import { useI18n } from "../../i18n";

interface Props {
  checked: boolean;
  onChange(checked: boolean): void;
  disabled?: boolean;
  invalid?: boolean;
  describedBy?: string;
}

/** The box a new account ticks. The texts open apart so nothing typed is lost. */
export function TermsConsent({ checked, onChange, disabled, invalid, describedBy }: Props) {
  const { t } = useI18n();
  const id = useId();
  return (
    <div className="check terms-consent">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        required
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.checked)}
      />
      <label className="check__label" htmlFor={id}>
        {t("terms.consent.before")} <a href={"/terminos/"} target="_blank" rel="noopener">{t("terms.link")}</a>{" "}
        {t("terms.consent.and")} <a href={"/privacidad/"} target="_blank" rel="noopener">{t("privacy.link")}</a>
      </label>
    </div>
  );
}
