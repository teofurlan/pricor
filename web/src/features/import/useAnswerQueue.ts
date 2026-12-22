import { useMemo, useRef, useState, type MutableRefObject } from "react";
import type { ApiClient, ApiError } from "../../shared/api/client";
import type { SessionState } from "../../shared/api/types";
import { toApiError } from "../../shared/lib/usePreview";
import type { StepId } from "../../shared/ui/organisms/Stepper";

type Options = {
  api: ApiClient;
  session: SessionState | null;
  generationRef: MutableRefObject<number>;
  stepRef: MutableRefObject<StepId>;
  remember: (next: SessionState) => void;
  setStep: (step: StepId) => void;
  setError: (error: ApiError | null) => void;
  setAnswerSaved: (saved: boolean) => void;
};

/** Optimistic answers plus a serialized request queue, so answers reach the server in the order they were given. */
export function useAnswerQueue({ api, session, generationRef, stepRef, remember, setStep, setError, setAnswerSaved }: Options) {
  const [localAnswers, setLocalAnswers] = useState<Record<string, string>>({});
  const answerQueueRef = useRef<Promise<void>>(Promise.resolve());
  const pendingAnswersRef = useRef<Record<string, string>>({});
  const [answeringCount, setAnsweringCount] = useState(0);
  // Counts refused answers, so leaving the step can tell that one of those it waited for was not saved.
  const answerFailuresRef = useRef(0);

  const effectiveAnswers = useMemo(
    () => ({ ...(session?.answers ?? {}), ...localAnswers }),
    [session?.answers, localAnswers],
  );

  /** Drop answers not yet confirmed; the server's answers are the truth from now on. */
  function forgetLocalAnswers() {
    setLocalAnswers({});
    pendingAnswersRef.current = {};
  }

  /** Start over: no answer still in flight may touch the next import. */
  function resetAnswerQueue() {
    generationRef.current += 1;
    answerQueueRef.current = Promise.resolve();
    setAnsweringCount(0);
    forgetLocalAnswers();
  }

  const answer = (questionId: string, option: string) => {
    if (!session) return;
    const sessionId = session.id;
    const generation = generationRef.current;
    // Show the selection immediately
    setLocalAnswers((prev) => ({ ...prev, [questionId]: option }));
    pendingAnswersRef.current[questionId] = option;
    setAnsweringCount((count) => count + 1);

    // Chain onto the queue to send answers to the server in order
    answerQueueRef.current = answerQueueRef.current
      .then(async () => {
        if (generation !== generationRef.current) return; // a new import started meanwhile
        try {
          const next = await api.answer(sessionId, questionId, option);
          if (generation !== generationRef.current) return;
          if (pendingAnswersRef.current[questionId] === option) {
            delete pendingAnswersRef.current[questionId];
          }
          remember(next);
          setAnswerSaved(true);
          setLocalAnswers(() => ({ ...next.answers, ...pendingAnswersRef.current }));
          if (
            Object.keys(pendingAnswersRef.current).length === 0 &&
            next.status === "ready_for_preview" &&
            stepRef.current === "questions"
          ) {
            setStep("preview");
          }
        } catch (failure) {
          if (generation !== generationRef.current) return;
          answerFailuresRef.current += 1;
          // A refused answer must not stay on screen as chosen; fall back to the server's answer.
          if (pendingAnswersRef.current[questionId] === option) {
            delete pendingAnswersRef.current[questionId];
            setLocalAnswers(({ [questionId]: _refused, ...rest }) => rest);
          }
          setError(toApiError(failure));
        } finally {
          if (generation === generationRef.current) setAnsweringCount((count) => Math.max(0, count - 1));
        }
      });
  };

  return { effectiveAnswers, answeringCount, answerQueueRef, answerFailuresRef, forgetLocalAnswers, resetAnswerQueue, answer };
}
