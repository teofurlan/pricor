import { useI18n } from "../../shared/i18n";

/** Where the page that explains which files Pricor can use lives (built from `pages/archivos.astro`). */
export const SUPPORTED_FILES_PATH = "/archivos";

/** Error codes caused by the file itself, where the supported-files page is the next step. */
const FILE_PROBLEMS = new Set(["unsupported_format", "unreadable_file", "file_too_large", "too_many_rows"]);

export function isFileProblem(code: string): boolean {
  return FILE_PROBLEMS.has(code);
}

/**
 * Link to the supported-files page. It opens in a new tab so an import in progress is not lost.
 */
export function SupportedFilesLink({ className }: { className?: string }) {
  const { t } = useI18n();
  return (
    <a className={className} href={SUPPORTED_FILES_PATH} target="_blank" rel="noopener noreferrer">
      {t("files.link")}
    </a>
  );
}
