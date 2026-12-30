import { useI18n } from "../../i18n";

interface Props {
  notice: "privacy.notice.list" | "privacy.notice.store" | "privacy.notice.account";
  className?: string;
}

/**
 * Says where data goes before it is sent, and that uploading a file accepts the terms.
 * The pages open apart so nothing typed or chosen is lost.
 */
export function PrivacyNotice({ notice, className = "field__hint" }: Props) {
  const { t } = useI18n();
  return (
    <p className={`privacy-notice ${className}`}>
      {t(notice)}{" "}
      {notice !== "privacy.notice.account" && (
        <>{t("terms.notice.upload")} <a href={"/terminos/"} target="_blank" rel="noopener">{t("terms.link")}</a>. </>
      )}
      <a href={"/privacidad/"} target="_blank" rel="noopener">{t("privacy.link")}</a>
    </p>
  );
}
