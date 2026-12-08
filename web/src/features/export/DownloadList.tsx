import { useI18n } from "../../shared/i18n";
import { CsvDelimiterControl } from "../../shared/ui/molecules/CsvDelimiterControl";

export interface DownloadLinks {
  products: { csv: string; xlsx: string };
  rejected: { csv: string; xlsx: string };
}

/** The two files of an approved import, each as XLSX and CSV. */
export function DownloadList({ links }: { links: DownloadLinks }) {
  const { t } = useI18n();
  return (
    <ul className="downloads" aria-label={t("approve.downloads")}>
      <li className="download">
        <span className="download__name">{t("approve.products")}</span>
        <a className="download__format download__format--primary" href={links.products.xlsx} download aria-label={t("approve.productsXlsx")}>XLSX</a>
        <a className="download__format" href={links.products.csv} download aria-label={t("approve.productsCsv")}>CSV</a>
      </li>
      <li className="download">
        <span className="download__name">{t("approve.rejectedRows")}</span>
        <a className="download__format" href={links.rejected.xlsx} download aria-label={t("approve.rejectedXlsx")}>XLSX</a>
        <a className="download__format" href={links.rejected.csv} download aria-label={t("approve.rejectedCsv")}>CSV</a>
      </li>
      <li className="download download--option"><CsvDelimiterControl /></li>
    </ul>
  );
}
