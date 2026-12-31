import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiError, ComparisonApiClient, SuppliersApiClient } from "../../shared/api/client";
import type { ComparedCost, ComparisonRateChoice, ComparisonTable, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import { AddProduct } from "./AddProduct";
import type { ComparisonPanel } from "./ComparedProductRow";
import { ComparisonView, type ComparisonOutcome } from "./ComparisonView";
import type { AddTarget } from "./picks";

/** Long enough to read, short enough not to linger over the table. */
const OUTCOME_MS = 8000;

export interface ComparisonContainerProps {
  api: ComparisonApiClient & SuppliersApiClient;
  dataReady: boolean;
  onUpload(): void;
  /** Whether the list of a cost can be opened now: not while another import would be lost. */
  canOpenRow?(cost: ComparedCost): boolean;
  onOpenRow?(cost: ComparedCost, supplierCode: string, supplier: string): void;
  /** The product to go to when the table arrives, for a link from another screen. */
  focusProduct?: string | null;
  /** Why the last list could not be opened. */
  openError?: ApiError | null;
  /** The rate the table is now read with, or none for the default one. Has to be stable. */
  onRateChoice?(choice: ComparisonRateChoice | undefined): void;
  /** Goes up when a product is saved outside this screen, to read the table again. */
  savedElsewhere?: number;
}

export function ComparisonContainer({
  api, dataReady, onUpload, canOpenRow, onOpenRow, focusProduct = null, openError = null, onRateChoice, savedElsewhere = 0,
}: ComparisonContainerProps) {
  const { t, language } = useI18n();
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [table, setTable] = useState<ComparisonTable | null>(null);
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [rateError, setRateError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState<ComparisonPanel | null>(null);
  const [adding, setAdding] = useState<AddTarget | null>(null);
  const [outcome, setOutcome] = useState<ComparisonOutcome | null>(null);
  // The server keeps no choice of rate: every reading of the table sends it again.
  const rateChoice = useRef<ComparisonRateChoice | undefined>(undefined);
  const lastLoad = useRef(0);

  const load = useCallback(async () => {
    const turn = ++lastLoad.current;
    setState("loading");
    setLoadError(null);
    try {
      const [data, names] = await Promise.all([api.compareProducts(rateChoice.current), api.listSuppliers()]);
      if (turn !== lastLoad.current) return;
      setTable(data);
      setSuppliers(names);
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

  // Without the loading state, which would close a form that is open.
  const seenElsewhere = useRef(savedElsewhere);
  useEffect(() => {
    if (seenElsewhere.current === savedElsewhere) return;
    seenElsewhere.current = savedElsewhere;
    const turn = ++lastLoad.current;
    api.compareProducts(rateChoice.current).then(
      (data) => {
        if (turn !== lastLoad.current) return;
        setTable(data);
        setState("ready");
      },
      (failure: unknown) => {
        if (turn !== lastLoad.current) return;
        setLoadError(describeFailure(failure, language));
        setState("error");
      },
    );
  }, [api, language, savedElsewhere]);

  useEffect(() => onRateChoice?.(undefined), [onRateChoice]);

  useEffect(() => {
    if (!outcome) return;
    const timer = window.setTimeout(() => setOutcome(null), OUTCOME_MS);
    return () => window.clearTimeout(timer);
  }, [outcome]);

  /** Saves one change, reads the costs again and says what happened. */
  async function runAction<T>(action: () => Promise<T>, describe: (saved: T) => ComparisonOutcome) {
    setBusy(true);
    setActionError(null);
    setOutcome(null);
    let done: ComparisonOutcome;
    try {
      done = describe(await action());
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
    setAdding(null);
    setBusy(false);
  }

  function startAdding(target: AddTarget | null) {
    setActionError(null);
    setOutcome(null);
    setPanel(null);
    setAdding(target);
  }

  function saveAdded(target: AddTarget, name: string, presentations: Presentation[]) {
    if (target.kind === "product") {
      void runAction(() => api.createComparedProduct(name, presentations), ({ id }) => ({
        product: id, message: t("comparison.done.add", { product: name }),
      }));
      return;
    }
    const { id } = target.product;
    const [presentation] = presentations;
    void runAction(() => api.setPresentation(id, presentation), () => ({
      product: id, message: t("comparison.done.units", { supplier: presentation.supplier }),
    }));
  }

  async function changeRate(choice: ComparisonRateChoice): Promise<boolean> {
    setBusy(true);
    setRateError(null);
    try {
      setTable(await api.compareProducts(choice));
      rateChoice.current = choice;
      onRateChoice?.(choice);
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
      suppliers={suppliers}
      focusProduct={focusProduct}
      openError={openError && describeFailure(openError, language)}
      adding={adding}
      addForm={adding && (
        <AddProduct
          api={api}
          target={adding}
          suppliers={suppliers}
          busy={busy}
          error={actionError}
          onSave={(name, presentations) => saveAdded(adding, name, presentations)}
          onCancel={() => startAdding(null)}
        />
      )}
      loadError={loadError}
      actionError={actionError}
      rateError={rateError}
      busy={busy}
      panel={panel}
      outcome={outcome}
      onRetry={() => void load()}
      onUpload={onUpload}
      onAdd={startAdding}
      canOpenRow={canOpenRow}
      onOpenRow={onOpenRow}
      onChangeRate={changeRate}
      onOpenPanel={(next) => {
        setActionError(null);
        setOutcome(null);
        setPanel(next);
      }}
      onRename={({ id }, name) =>
        void runAction(() => api.renameComparedProduct(id, name), () => ({
          product: id, message: t("comparison.done.rename", { product: name }),
        }))}
      onDelete={({ id, name }) =>
        void runAction(() => api.deleteComparedProduct(id), () => ({
          product: null, message: t("comparison.done.delete", { product: name }),
        }))}
      onSetPresentation={({ id }, presentation) =>
        void runAction(() => api.setPresentation(id, presentation), () => ({
          product: id, message: t("comparison.done.units", { supplier: presentation.supplier }),
        }))}
      onRemoveSupplier={({ id, name }, supplier) =>
        void runAction(() => api.removePresentation(id, supplier), () => ({
          product: id, message: t("comparison.done.remove", { supplier, product: name }),
        }))}
    />
  );
}
