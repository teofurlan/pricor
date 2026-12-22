import { useEffect, useState } from "react";
import type { ApiClient, OutputFormatApiClient } from "../shared/api/client";
import type { OutputFormat } from "../shared/api/types";
import { useI18n } from "../shared/i18n";

/** The saved output format and the two one-line summaries of it (sidebar and approve bar). */
export function useOutputFormat({ formatApi, dataReady }: { formatApi: (ApiClient & OutputFormatApiClient) | null; dataReady: boolean }) {
  const { t } = useI18n();
  const [savedFormat, setSavedFormat] = useState<OutputFormat | null>(null);
  useEffect(() => {
    if (!formatApi || !dataReady) return;
    let active = true;
    formatApi.getOutputFormat()
      .then((stored) => { if (active) setSavedFormat(stored); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [formatApi, dataReady]);
  const confirmedFormat = savedFormat?.state === "confirmed" ? savedFormat : null;
  // The selling price is only worth showing while a column of the file uses it.
  const pricedMarkup = confirmedFormat?.columns.some((column) => column.source === confirmedFormat.selling_price_source)
    ? confirmedFormat.pricing?.markup_percent ?? null
    : null;
  const formatCount = confirmedFormat?.columns.length ?? 0;
  const sidebarFormatHint = confirmedFormat
    ? t(formatCount === 1 ? "nav.formatCustom.one" : "nav.formatCustom", { n: formatCount })
    : t("nav.formatStandard");
  const approveFormatSummary = confirmedFormat
    ? t(formatCount === 1 ? "format.approveBarCustom.one" : "format.approveBarCustom", { n: formatCount })
    : t("format.approveBarStandard");
  return { setSavedFormat, sidebarFormatHint, approveFormatSummary, pricedMarkup };
}
