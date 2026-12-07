import { useEffect, useRef } from "react";
import type { ApiError } from "../../shared/api/client";
import { useI18n } from "../../shared/i18n";
import { describeNotAPriceList } from "../../shared/i18n/serverText";
import { SupportedFilesLink } from "../../shared/ui/molecules/SupportedFilesLink";
import { Button } from "../../shared/ui/atoms/Button";

interface Props {
  error: ApiError;
  /** The file the server stopped, so the user can tell which one the "seguir igual" answer is about. */
  fileName: string;
  busy: boolean;
  onContinueAnyway(): void;
}

/** A file that does not look like a price list: what was detected, and a way through for a list the check got wrong. */
export function NotAPriceListNotice({ error, fileName, busy, onContinueAnyway }: Props) {
  const { t, language } = useI18n();
  const { headline, detected } = describeNotAPriceList(error.details, language);
  const ref = useRef<HTMLDivElement>(null);
  // The retry button disappears with the failed attempt, so focus lands on the notice each time it comes back.
  useEffect(() => ref.current?.focus(), [error]);
  return (
    <div ref={ref} tabIndex={-1} role="alert" className="error not-a-price-list">
      <p className="not-a-price-list__headline">{headline}</p>
      {detected && <p className="not-a-price-list__detected">{detected}</p>}
      <p className="not-a-price-list__file">{t("error.notAPriceList.file", { file: fileName })}</p>
      <div className="not-a-price-list__actions">
        <Button disabled={busy} onClick={onContinueAnyway}>{t("error.notAPriceList.continue")}</Button>
        <SupportedFilesLink className="supported-files-link" />
      </div>
    </div>
  );
}
