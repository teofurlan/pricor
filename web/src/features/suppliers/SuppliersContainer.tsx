import { useCallback, useEffect, useState } from "react";
import type { SupplierManagementApiClient, SupplierMarkupApiClient } from "../../shared/api/client";
import type { SuppliersOverview } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import type { SupplierPanel } from "./SupplierRow";
import { SuppliersView } from "./SuppliersView";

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
  const { language } = useI18n();
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [overview, setOverview] = useState<SuppliersOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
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

  async function runAction(action: () => Promise<void>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      onSuppliersChanged?.();
      const updated = await api.listSupplierDetails();
      setOverview(updated);
      setState("ready");
      setActiveRow(null);
    } catch (failure) {
      setActionError(describeFailure(failure, language));
    } finally {
      setBusy(false);
    }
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
      onRetry={() => void load()}
      onUpload={onUpload}
      onSelectPanel={(supplier, panel) => {
        setActionError(null);
        setActiveRow(panel ? { supplier, panel } : null);
      }}
      onSaveMarkup={(supplier, markup) => {
        if (!markupApi) return;
        void runAction(async () => {
          await markupApi.setSupplierMarkup(supplier, markup);
        });
      }}
      onRename={(supplier, newName) => {
        void runAction(async () => {
          await api.renameSupplier(supplier, newName);
        });
      }}
      onMerge={(source, target) => {
        void runAction(async () => {
          await api.mergeSuppliers(source, target);
        });
      }}
      onDelete={(supplier) => {
        void runAction(async () => {
          await api.deleteSupplier(supplier);
        });
      }}
      onOpenNotesForSupplier={onOpenNotesForSupplier}
    />
  );
}
