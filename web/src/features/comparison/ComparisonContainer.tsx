import { useCallback, useEffect, useRef, useState } from "react";
import type { ComparisonApiClient, SuppliersApiClient } from "../../shared/api/client";
import type { ComparisonRateChoice, ComparisonTable } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import type { ComparisonPanel } from "./ComparedProductRow";
import { ComparisonView, type ComparisonOutcome } from "./ComparisonView";

/** Long enough to read, short enough not to linger over the table. */
const OUTCOME_MS = 8000;

export interface ComparisonContainerProps {
  api: ComparisonApiClient & SuppliersApiClient;
  dataReady: boolean;
  onUpload(): void;
}

export function ComparisonContainer({ api, dataReady, onUpload }: ComparisonContainerProps) {
  const { t, language } = useI18n();
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [table, setTable] = useState<ComparisonTable | null>(null);
  const [supplierCount, setSupplierCount] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [rateError, setRateError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState<ComparisonPanel | null>(null);
  const [outcome, setOutcome] = useState<ComparisonOutcome | null>(null);
  // The server keeps no choice of rate: every reading of the table sends it again.
  const rateChoice = useRef<ComparisonRateChoice | undefined>(undefined);
  const lastLoad = useRef(0);

  const load = useCallback(async () => {
    const turn = ++lastLoad.current;
    setState("loading");
    setLoadError(null);
    try {
      const [data, suppliers] = await Promise.all([api.compareProducts(rateChoice.current), api.listSuppliers()]);
      if (turn !== lastLoad.current) return;
      setTable(data);
      setSupplierCount(suppliers.length);
      setState("ready");
    } catch (failure) {
      if (turn !== lastLoad.current) return;
      setLoadError(describeFailure(failure, language));
      setState("error");
    }
  }, [api, language]);

  useEffect(() => {
    if (!dataReady) return;
    void load();
    return () => {
      lastLoad.current += 1; // an answer that arrives later is not for this screen
    };
  }, [dataReady, load]);

  useEffect(() => {
    if (!outcome) return;
    const timer = window.setTimeout(() => setOutcome(null), OUTCOME_MS);
    return () => window.clearTimeout(timer);
  }, [outcome]);

  /** Saves one change, reads the costs again and says what happened. */
  async function runAction(action: () => Promise<unknown>, done: ComparisonOutcome) {
    setBusy(true);
    setActionError(null);
    setOutcome(null);
    try {
      await action();
    } catch (failure) {
      setActionError(describeFailure(failure, language));
      setBusy(false);
      return;
    }
    try {
      setTable(await api.compareProducts(rateChoice.current));
      setOutcome(done);
    } catch {
      // The change is saved; only the table on screen is out of date.
      setLoadError(t("suppliers.refreshFailed", { outcome: done.message }));
      setState("error");
    }
    setPanel(null);
    setBusy(false);
  }

  async function changeRate(choice: ComparisonRateChoice): Promise<boolean> {
    setBusy(true);
    setRateError(null);
    try {
      setTable(await api.compareProducts(choice));
      rateChoice.current = choice;
      return true;
    } catch (failure) {
      setRateError(describeFailure(failure, language));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <ComparisonView
      state={state}
      table={table}
      supplierCount={supplierCount}
      loadError={loadError}
      actionError={actionError}
      rateError={rateError}
      busy={busy}
      panel={panel}
      outcome={outcome}
      onRetry={() => void load()}
      onUpload={onUpload}
      onChangeRate={changeRate}
      onOpenPanel={(next) => {
        setActionError(null);
        setOutcome(null);
        setPanel(next);
      }}
      onRename={({ id }, name) =>
        void runAction(() => api.renameComparedProduct(id, name), {
          product: id, message: t("comparison.done.rename", { product: name }),
        })}
      onDelete={({ id, name }) =>
        void runAction(() => api.deleteComparedProduct(id), {
          product: null, message: t("comparison.done.delete", { product: name }),
        })}
      onSetPresentation={({ id }, presentation) =>
        void runAction(() => api.setPresentation(id, presentation), {
          product: id, message: t("comparison.done.units", { supplier: presentation.supplier }),
        })}
      onRemoveSupplier={({ id, name }, supplier) =>
        void runAction(() => api.removePresentation(id, supplier), {
          product: id, message: t("comparison.done.remove", { supplier, product: name }),
        })}
    />
  );
}
