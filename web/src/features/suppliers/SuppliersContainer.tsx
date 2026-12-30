import { useCallback, useEffect, useState } from "react";
import type { SupplierManagementApiClient, SupplierMarkupApiClient } from "../../shared/api/client";
import type { SuppliersOverview } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { percentText } from "../../shared/lib/markup";
import { describeFailure } from "../../shared/i18n/serverText";
import type { SupplierPanel } from "./SupplierRow";
import { SuppliersView, type SuppliersOutcome } from "./SuppliersView";

/** Long enough to read, short enough not to linger over the list. */
const OUTCOME_MS = 8000;

export interface SuppliersContainerProps {
  api: SupplierManagementApiClient;
  markupApi?: SupplierMarkupApiClient | null;
  dataReady: boolean;
  /** Bumped when notes change outside this view so visible supplier notes stay fresh. */
  refreshVersion?: number;
  onUpload(): void;
  onSuppliersChanged?: () => void;
  onOpenNotesForSupplier?: (supplierName: string) => void;
}

export function SuppliersContainer({
  api,
  markupApi = null,
  dataReady,
  refreshVersion = 0,
  onUpload,
  onSuppliersChanged,
  onOpenNotesForSupplier,
}: SuppliersContainerProps) {
  const { t, language } = useI18n();
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [overview, setOverview] = useState<SuppliersOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<SuppliersOutcome | null>(null);
  const [activeRow, setActiveRow] = useState<{ supplier: string; panel: SupplierPanel } | null>(null);

  const load = useCallback(async () => {
    setState((current) => (overview === null ? "loading" : current));
    setLoadError(null);
    try {
      const data = await api.listSupplierDetails();
      setOverview(data);
      setState("ready");
    } catch (failure) {
      setLoadError(describeFailure(failure, language));
      setState("error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, language]);

  useEffect(() => {
    if (!dataReady) return;
    let active = true;
    setLoadError(null);
    if (overview === null) setState("loading");
    api
      .listSupplierDetails()
      .then((data) => {
        if (!active) return;
        setOverview(data);
        setState("ready");
      })
      .catch((failure) => {
        if (!active) return;
        setLoadError(describeFailure(failure, language));
        setState("error");
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, dataReady, refreshVersion]);

  useEffect(() => {
    if (!outcome) return;
    const timer = window.setTimeout(() => setOutcome(null), OUTCOME_MS);
    return () => window.clearTimeout(timer);
  }, [outcome]);

  /** Runs one change, then says what happened and which supplier is left to look at. */
  async function runAction(action: () => Promise<SuppliersOutcome>) {
    setBusy(true);
    setActionError(null);
    setOutcome(null);
    let done: SuppliersOutcome;
    try {
      done = await action();
    } catch (failure) {
      setActionError(describeFailure(failure, language));
      setBusy(false);
      return;
    }
    onSuppliersChanged?.();
    try {
      setOverview(await api.listSupplierDetails());
      setState("ready");
      setOutcome(done);
    } catch {
      // The change is saved; only the list on screen is out of date.
      setLoadError(t("suppliers.refreshFailed", { outcome: done.message }));
      setState("error");
    }
    setActiveRow(null);
    setBusy(false);
  }

  return (
    <SuppliersView
      state={state}
      overview={overview}
      loadError={loadError}
      actionError={actionError}
      busy={busy}
      canEditMarkup={markupApi !== null}
      activeRow={activeRow}
      outcome={outcome}
      onRetry={() => void load()}
      onUpload={onUpload}
      onSelectPanel={(supplier, panel) => {
        setActionError(null);
        setOutcome(null);
        setActiveRow(panel ? { supplier, panel } : null);
      }}
      onSaveMarkup={(supplier, markup) => {
        if (!markupApi) return;
        void runAction(async () => {
          const saved = await markupApi.setSupplierMarkup(supplier, markup);
          const own = percentText(saved.markup_percent, language);
          return {
            supplier,
            message: own
              ? t("suppliers.done.markup", { supplier, pct: own })
              : t("suppliers.done.markupCleared", { supplier }),
          };
        });
      }}
      onRename={(supplier, newName) => {
        void runAction(async () => {
          const { name } = await api.renameSupplier(supplier, newName);
          return { supplier: name, message: t("suppliers.done.rename", { supplier, name }) };
        });
      }}
      onMerge={(source, target) => {
        void runAction(async () => {
          const { name, compared_products_kept: kept } = await api.mergeSuppliers(source, target);
          const merged = t("suppliers.done.merge", { source, target: name });
          if (kept === 0) return { supplier: name, message: merged };
          const stayed = t(kept === 1 ? "suppliers.done.mergeKept.one" : "suppliers.done.mergeKept.other", {
            count: formatInteger(kept, language),
            target: name,
          });
          return { supplier: name, message: `${merged} ${stayed}` };
        });
      }}
      onDelete={(supplier) => {
        void runAction(async () => {
          await api.deleteSupplier(supplier);
          return { supplier: null, message: t("suppliers.done.delete", { supplier }) };
        });
      }}
      onOpenNotesForSupplier={onOpenNotesForSupplier}
    />
  );
}
