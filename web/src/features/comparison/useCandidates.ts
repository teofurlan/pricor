import { useCallback, useEffect, useRef, useState } from "react";
import type { ComparisonApiClient } from "../../shared/api/client";
import type { CandidateComment, ProductCandidate, ProductCandidates } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";

/** What a model says of the candidates. It comes later, or not at all. */
export type Comments = CandidateComment[] | "loading" | "failed";

/** The rows that may be the same as one row, and then what a model suggests about them. */
export function useCandidates(api: ComparisonApiClient, supplier: string | undefined, code: string | undefined) {
  const { language } = useI18n();
  const [found, setFound] = useState<ProductCandidates | null>(null);
  const [comments, setComments] = useState<Comments>("loading");
  const [error, setError] = useState<string | null>(null);
  const turn = useRef(0);

  const suggest = useCallback(async () => {
    if (supplier === undefined || code === undefined) return;
    const current = ++turn.current;
    setFound(null);
    setComments("loading");
    setError(null);
    let answer: ProductCandidates;
    try {
      answer = await api.suggestCandidates(supplier, code);
    } catch (failure) {
      if (current === turn.current) setError(describeFailure(failure, language));
      return;
    }
    if (current !== turn.current) return;
    setFound(answer);
    if (answer.candidates.length === 0) return;
    try {
      const said = await api.commentCandidates(supplier, code);
      if (current === turn.current) setComments(said.comments);
    } catch {
      if (current === turn.current) setComments("failed");
    }
  }, [api, language, supplier, code]);

  useEffect(() => {
    void suggest();
    return () => {
      turn.current += 1;
    };
  }, [suggest]);

  const candidates: ProductCandidate[] | null = found?.candidates ?? null;
  return { found, candidates, comments, error, retry: suggest };
}
