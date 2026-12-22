import { useEffect, useRef, useState } from "react";
import type { ApiError } from "../../shared/api/client";
import type { ImportProgressStage, SessionState } from "../../shared/api/types";
import { toApiError } from "../../shared/lib/usePreview";
import type { StepId } from "../../shared/ui/organisms/Stepper";
import { SLOW_START_MS } from "./steps";

/** The core every other part of the flow leans on: the session under review, the current step, the busy/error state and the guards against stale replies. */
export function useImportSession() {
  const [session, setSession] = useState<SessionState | null>(null);
  const sessionRef = useRef<SessionState | null>(null);
  const [step, setStep] = useState<StepId>("upload");
  const stepRef = useRef<StepId>(step);
  stepRef.current = step;
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);
  const busyCountRef = useRef(0);
  const creatingImportRef = useRef(false);
  const [busy, setBusy] = useState(false);
  // True while an import is being created; after a few seconds the wait gets an honest note (cold model start).
  const [starting, setStarting] = useState(false);
  const [importStage, setImportStage] = useState<ImportProgressStage | null>(null);
  const [slowStart, setSlowStart] = useState(false);
  useEffect(() => {
    if (!starting) {
      setImportStage(null);
      return;
    }
    const timer = setTimeout(() => setSlowStart(true), SLOW_START_MS);
    return () => {
      clearTimeout(timer);
      setSlowStart(false);
    };
  }, [starting]);
  const [error, setError] = useState<ApiError | null>(null);
  // Bumped for every new import, so a late reply about the previous one is ignored.
  const generationRef = useRef(0);

  async function run(action: () => Promise<void>): Promise<boolean> {
    busyCountRef.current += 1;
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (failure) {
      setError(toApiError(failure));
      return false;
    } finally {
      busyCountRef.current = Math.max(0, busyCountRef.current - 1);
      if (busyCountRef.current === 0) setBusy(false);
    }
  }

  return {
    session, setSession, sessionRef,
    step, setStep, stepRef,
    mountedRef, busyCountRef, creatingImportRef,
    busy, setBusy,
    starting, setStarting, importStage, setImportStage, slowStart,
    error, setError,
    generationRef,
    run,
  };
}
