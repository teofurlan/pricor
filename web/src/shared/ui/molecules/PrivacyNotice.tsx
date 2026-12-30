import { useI18n } from "../../i18n";

interface Props {
  notice: "privacy.notice.list" | "privacy.notice.store" | "privacy.notice.account";
  className?: string;
}

/** Says where data goes before it is sent. The policy opens apart so nothing typed or chosen is lost. */
export function PrivacyNotice({ notice, className = "field__hint" }: Props) {
  const { t } = useI18n();
  return (
    <p className={`privacy-notice ${className}`}>
      {t(notice)} <a href={"/privacidad/"} target="_blank" rel="noopener">{t("privacy.link")}</a>
    </p>
  );
}
