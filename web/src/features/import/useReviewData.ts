import { useCallback, useEffect, useState } from "react";
import type { ApiClient, ApiError, ExportFile, ExportSheet, SuppliersApiClient } from "../../shared/api/client";
import type { PriceReport, ResolveRowsInput, ResolveRowsResult, SessionState } from "../../shared/api/types";
import { formatFigure, formatInteger } from "../../shared/lib/decimalText";
import { useI18n } from "../../shared/i18n";
import { toApiError, usePreview } from "../../shared/lib/usePreview";
import type { StepId } from "../../shared/ui/organisms/Stepper";
import type { Comparison } from "./RemitoSummary";
import type { SampleData } from "./SamplePreview";
import { isStageThree } from "./useStageModel";

interface Args {
  api: ApiClient;
  session: SessionState | null;
  step: StepId;
  dataReady: boolean;
  workspaceLink: string | null;
  suppliersApi: SuppliersApiClient | null;
  suppliersRefreshVersion?: number;
  setError(error: ApiError | null): void;
}

/** What the review steps read from the server for the import on screen: sample, preview, comparison, exported sheets and row fixes. */
export function useReviewData({ api, session, step, dataReady, workspaceLink, suppliersApi, suppliersRefreshVersion = 0, setError }: Args) {
  const { t, language } = useI18n();
  const [savedSuppliers, setSavedSuppliers] = useState<string[]>([]);
  const [reportState, setReportState] = useState<Comparison | null>(null);
  const [sample, setSample] = useState<SampleData | null>(null);
  const [sheets, setSheets] = useState<Partial<Record<ExportFile, ExportSheet>>>({});
  // A rate changed on the preview step reloads it; say so, since the figures move under the user.
  const [rateChanged, setRateChanged] = useState(false);
  const [resolutionRevision, setResolutionRevision] = useState(0);
  const [resolutionNotice, setResolutionNotice] = useState<string | null>(null);
  const [restoringIgnored, setRestoringIgnored] = useState(false);

  const approvedId = session?.approved ? session.id : null;
  const reportSessionId =
    session !== null && isStageThree(step) && (session.approved || session.status === "ready_for_preview")
      ? session.id
      : null;

  useEffect(() => {
    if (!suppliersApi || !dataReady) return;
    let active = true;
    suppliersApi.listSuppliers()
      .then((names) => { if (active) setSavedSuppliers(names); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [suppliersApi, dataReady, workspaceLink, approvedId, suppliersRefreshVersion]);

  // The file preview reads the exported file itself, so it can only exist once the user signed.
  useEffect(() => {
    setSheets({});
    if (!approvedId) return;
    let active = true;
    for (const file of ["products", "rejected"] as const) {
      api.exportSheet(approvedId, file)
        .then((loaded) => { if (active) setSheets((current) => ({ ...current, [file]: loaded })); })
        // The downloads stay available; a preview is a convenience and is simply left out.
        .catch(() => undefined);
    }
    return () => { active = false; };
  }, [api, approvedId]);

  useEffect(() => {
    if (session?.id) {
      api.getSample(session.id, 5)
        .then(setSample)
        .catch(() => setSample(null));
    } else {
      setSample(null);
    }
  }, [session?.id, session?.header?.row_index]);

  const previewEnabled =
    session !== null &&
    (step === "preview" || step === "format" || step === "approve" || (step === "questions" && session.status === "ready_for_preview"));
  // Everything the server uses to compute the preview; when it changes, the preview is stale.
  const planRevision = session
    ? JSON.stringify([session.header.row_index, session.columns.map((item) => item.role), session.answers, session.fx?.snapshot, resolutionRevision])
    : "";
  const preview = usePreview(api, session?.id ?? null, previewEnabled, planRevision);

  // The comparison with the supplier's previous approved list is available both before signing (ready_for_preview) and after approval.
  useEffect(() => {
    setReportState(null);
    if (!reportSessionId) return;
    let active = true;
    (async () => api.report(reportSessionId))()
      .then((report) => {
        if (active) setReportState(report?.summary ? { kind: "report", report: report as PriceReport } : { kind: "unknown" });
      })
      .catch((failure) => {
        if (!active) return;
        const error = toApiError(failure);
        setReportState(error.code === "no_previous_import" || error.status === 404 ? { kind: "first" } : { kind: "unknown" });
      });
    return () => { active = false; };
  }, [api, reportSessionId, session?.approved, planRevision]);

  const loadRowContext = useCallback(
    (rowNumber: number) => api.getRowContext!(session!.id, rowNumber, 2),
    [api, session?.id],
  );

  const handleResolveRows = async (input: ResolveRowsInput): Promise<ResolveRowsResult> => {
    if (!session || !api.resolveRows) {
      throw new Error("Row resolution is not available");
    }
    const result = await api.resolveRows(session.id, input);
    const countText = formatInteger(result.affected, language);
    if (input.action === "restore_ignored") {
      setResolutionNotice(t(result.affected === 1 ? "preview.resolve.restored.one" : "preview.resolve.restored.other", { count: countText }));
    } else if (input.action === "ignore_row" || input.action === "ignore_by_reason") {
      setResolutionNotice(t(result.affected === 1 ? "preview.resolve.ignored.one" : "preview.resolve.ignored.other", { count: countText }));
    } else {
      setResolutionNotice(t(result.affected === 1 ? "preview.resolve.done.one" : "preview.resolve.done.other", { count: countText }));
    }
    if (preview.filter.status === "rejected" && result.totals.rejected === 0) {
      preview.setFilter({ ...preview.filter, status: "all" });
    } else {
      setResolutionRevision((value) => value + 1);
    }
    return result;
  };

  const handleRestoreIgnored = async () => {
    if (!api.resolveRows || restoringIgnored) return;
    setRestoringIgnored(true);
    setError(null);
    try {
      await handleResolveRows({ action: "restore_ignored" });
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setRestoringIgnored(false);
    }
  };

  const finalCosts = preview.page?.items
    ? preview.page.items
        .slice(0, 5)
        .map((item) =>
          item.record?.unit_cost_net ? formatFigure(`${item.record.unit_cost_net} ${item.record.currency ?? ""}`.trim(), language) : null,
        )
    : undefined;

  const comparison: Comparison = reportSessionId ? reportState ?? { kind: "loading" } : { kind: "unknown" };

  return {
    savedSuppliers, sample, setSample, sheets,
    rateChanged, setRateChanged, resolutionRevision, setResolutionRevision, resolutionNotice, setResolutionNotice,
    restoringIgnored, planRevision, preview, comparison, finalCosts,
    loadRowContext, handleResolveRows, handleRestoreIgnored,
  };
}
