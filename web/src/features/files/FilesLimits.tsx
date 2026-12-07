import type { UploadLimits } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";

const FORMATS: readonly { name: TextKey; extensions: readonly string[] }[] = [
  { name: "files.format.excel", extensions: [".xls", ".xlsm", ".xlsx"] },
  { name: "files.format.csv", extensions: [".csv"] },
  { name: "files.format.pdf", extensions: [".pdf"] },
];

const MEGABYTE = 1024 * 1024;

/** One decimal, always down: the page must never announce more than the server accepts. */
const roundedDown = (megabytes: number) => Math.floor(megabytes * 10) / 10;

interface Props {
  /** What `GET /config` reported; null when it is unknown, and then no number is shown. */
  limits: UploadLimits | null;
}

/** The formats Pricor reads and, when the server told us, how large a file may be. */
export function FilesLimits({ limits }: Props) {
  const { t, language } = useI18n();
  const locale = language === "es" ? "es-AR" : "en-US";
  const numbers = new Intl.NumberFormat(locale);
  const sizes = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  return (
    <div className="files__limits">
      <h3 className="files__subtitle">{t("files.limits.formats")}</h3>
      <ul className="files__list">
        {FORMATS.map(({ name, extensions }) => {
          const accepted = limits ? extensions.filter((extension) => limits.extensions.includes(extension)) : [];
          if (limits && accepted.length === 0) return null;
          return (
            <li key={name}>
              {limits ? t("files.format.item", { name: t(name), extensions: accepted.join(", ") }) : t(name)}
            </li>
          );
        })}
      </ul>
      {limits && (
        <>
          <h3 className="files__subtitle">{t("files.limits.limits")}</h3>
          <ul className="files__list">
            <li>{t("files.limits.size", { size: `${sizes.format(roundedDown(limits.max_upload_bytes / MEGABYTE))} MB` })}</li>
            <li>{t("files.limits.rows", { rows: numbers.format(limits.max_rows) })}</li>
            <li>{t("files.limits.visionPages", { pages: numbers.format(limits.max_vision_pages) })}</li>
          </ul>
        </>
      )}
    </div>
  );
}
