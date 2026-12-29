import { useEffect, useRef, useState, type MutableRefObject } from "react";
import type { ApiClient, SampleApiClient } from "../../shared/api/client";
import type { CreateImportInput, ImportProgressStage, Language, SessionState } from "../../shared/api/types";
import type { ShellView } from "../../shared/ui/organisms/Sidebar";
import { clearHandoffParam, saveHandoff, takeHandoff, type Handoff } from "../../shared/lib/handoff";

type Options = {
  api: ApiClient;
  language: Language;
  expectsHandoff: boolean;
  dataReady: boolean;
  whenWorkspaceReady(): Promise<void>;
  busy: boolean;
  googleConflict: unknown;
  googleConflictRef: MutableRefObject<unknown>;
  sampleApi: (ApiClient & SampleApiClient) | null;
  mountedRef: MutableRefObject<boolean>;
  busyCountRef: MutableRefObject<number>;
  creatingImportRef: MutableRefObject<boolean>;
  sessionRef: MutableRefObject<SessionState | null>;
  lastInputRef: MutableRefObject<CreateImportInput | null>;
  run: (action: () => Promise<void>) => Promise<boolean>;
  resetQueue: () => void;
  resetAnswerQueue: () => void;
  setView: (view: ShellView) => void;
  setStarting: (starting: boolean) => void;
  setImportStage: (stage: ImportProgressStage | null) => void;
  open: (created: SessionState) => void;
};

/** A file or sample chosen on the landing page: taken once when entered via `/app?handoff`, then imported. */
export function useHandoff(options: Options) {
  const { api, language, expectsHandoff, dataReady, whenWorkspaceReady, busy, googleConflict, googleConflictRef, sampleApi, mountedRef, busyCountRef, creatingImportRef, sessionRef } = options;
  const [handoffReading, setHandoffReading] = useState<{ fileName: string; supplierName: string } | null>(null);
  const [failedHandoff, setFailedHandoff] = useState<Handoff | null>(null);
  const deferredHandoffRef = useRef<Handoff | null>(null);
  const handoffTried = useRef(false);
  const startHandoffRef = useRef<(handoff: Handoff) => Promise<void>>(async () => undefined);
  startHandoffRef.current = async (handoff) => {
    if (creatingImportRef.current || sessionRef.current !== null) {
      void saveHandoff(handoff).catch(() => undefined);
      return;
    }
    creatingImportRef.current = true;
    clearHandoffParam();
    setFailedHandoff(null);
    options.resetQueue();
    options.setView("upload");
    // The reading state shows in the dropzone from the first moment, sample download included.
    setHandoffReading({ fileName: handoff.file?.name ?? "", supplierName: handoff.supplierName });
    let resolvedFile = handoff.file;
    try {
      const ok = await options.run(async () => {
        if (!resolvedFile) {
          const sampleId = handoff.sampleId;
          if (!sampleApi || !sampleId) throw new Error(`Unknown sample ${sampleId ?? ""}`);
          const listing = (await sampleApi.listSamples()).find((item) => item.id === sampleId);
          if (!listing) throw new Error(`Unknown sample ${sampleId}`);
          setHandoffReading({ fileName: listing.title[language] || listing.file_name, supplierName: handoff.supplierName });
          resolvedFile = await sampleApi.downloadSample(listing);
        }
        options.resetAnswerQueue();
        options.setStarting(true);
        try {
          await whenWorkspaceReady();
          const input: CreateImportInput = { file: resolvedFile, supplierName: handoff.supplierName, language, ...(handoff.note && { note: handoff.note }) };
          options.lastInputRef.current = input;
          const created = typeof api.createImportWithProgress === "function"
            ? await api.createImportWithProgress(input, options.setImportStage)
            : await api.createImport(input);
          options.open(created);
        } finally {
          options.setStarting(false);
        }
      });
      if (!ok) {
        setFailedHandoff(resolvedFile ? { ...handoff, file: resolvedFile } : handoff);
      }
    } finally {
      creatingImportRef.current = false;
      setHandoffReading(null);
    }
  };
  useEffect(() => {
    if (!expectsHandoff || !dataReady || handoffTried.current) return;
    handoffTried.current = true;
    void takeHandoff().then((handoff) => {
      if (!handoff) {
        clearHandoffParam();
        return;
      }
      // Never start a second import over one the user already submitted or is reviewing.
      // Keep `?handoff` intact when restoring so a reload can still recover if the manual import fails.
      if (!mountedRef.current || creatingImportRef.current || sessionRef.current !== null) {
        void saveHandoff(handoff).catch(() => undefined);
        return;
      }
      // Another non-import operation (such as Google sign-in) is in flight: resume once it settles.
      if (busyCountRef.current > 0 || googleConflictRef.current !== null) {
        deferredHandoffRef.current = handoff;
        return;
      }
      return startHandoffRef.current(handoff);
    });
  }, [expectsHandoff, dataReady]);

  useEffect(() => {
    if (busy || googleConflict !== null || !deferredHandoffRef.current) return;
    const pending = deferredHandoffRef.current;
    deferredHandoffRef.current = null;
    if (creatingImportRef.current || sessionRef.current !== null) {
      void saveHandoff(pending).catch(() => undefined);
      return;
    }
    void startHandoffRef.current(pending);
  }, [busy, googleConflict]);

  return { handoffReading, failedHandoff, setFailedHandoff, startHandoffRef };
}
