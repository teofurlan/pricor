import { useCallback, useEffect, useState } from "react";
import type { ApiClient, ApiError } from "../../shared/api/client";
import type { PriceReport } from "../../shared/api/types";
import { ErrorBanner } from "../../shared/ui/organisms/ErrorBanner";
import { CheapestNotice } from "../comparison";
import { PriceReportView } from "./PriceReportView";
import { useI18n } from "../../shared/i18n";
import { useCsvDelimiter } from "../../shared/lib/csvDelimiter";
import { percentToRatio, ratioToPercent } from "../../shared/lib/percent";
import { toApiError } from "../../shared/lib/usePreview";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";

const STORAGE_KEY = "pricor.anomalyThresholdPercent";

type Load =
  | { state: "loading" }
  | { state: "first_import" }
  | { state: "failed"; error: ApiError }
  | { state: "ready"; report: PriceReport };

// The threshold the user picked last is a per-browser convenience; the page works without it.
function rememberedThreshold(): string | undefined {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    return stored === null ? undefined : (percentToRatio(stored) ?? undefined);
  } catch {
    return undefined;
  }
}

function remember(ratio: string) {
  try {
    localStorage.setItem(STORAGE_KEY, ratioToPercent(ratio));
  } catch {
    // Storage can be blocked; the threshold simply is not remembered.
  }
}

/**
 * What a list changes: who is the cheapest supplier of a compared product, which does not need a previous
 * list, and the price-change report, or a quiet note when there is nothing to compare.
 */
export function PriceChanges(props: { api: ApiClient; sessionId: string; supplierName: string }) {
  return (
    <div className="stack">
      <CheapestNotice api={props.api} sessionId={props.sessionId} />
      <Report {...props} />
    </div>
  );
}

function Report({
  api,
  sessionId,
  supplierName,
}: {
  api: ApiClient;
  sessionId: string;
  supplierName: string;
}) {
  const [delimiter] = useCsvDelimiter();
  const { t } = useI18n();
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [busy, setBusy] = useState(false);

  const fetchReport = useCallback(
    async (threshold: string | undefined) => {
      setBusy(true);
      try {
        setLoad({ state: "ready", report: await api.report(sessionId, threshold) });
      } catch (failure) {
        const error = toApiError(failure);
        setLoad(error.code === "no_previous_import" ? { state: "first_import" } : { state: "failed", error });
      } finally {
        setBusy(false);
      }
    },
    [api, sessionId],
  );

  useEffect(() => {
    void fetchReport(rememberedThreshold());
  }, [fetchReport]);

  const apply = (ratio: string) => {
    remember(ratio);
    void fetchReport(ratio);
  };

  switch (load.state) {
    case "loading":
      return <TapeLoader text={t("report.loading")} />;
    case "first_import":
      return <p className="lede">{t("report.empty", { supplier: supplierName })}</p>;
    case "failed":
      return <ErrorBanner error={load.error} />;
    case "ready":
      // The CSV follows the threshold of the report on screen.
      return (
        <PriceReportView
          report={load.report}
          csvUrl={api.reportUrl(sessionId, load.report.threshold, "csv", delimiter)}
          xlsxUrl={api.reportUrl(sessionId, load.report.threshold, "xlsx")}
          busy={busy}
          onThreshold={apply}
        />
      );
  }
}
