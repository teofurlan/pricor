import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../shared/api/client";
import type { PreviewFilter, PreviewPage } from "../shared/api/types";

export const PREVIEW_PAGE_SIZE = 50;
export const DEFAULT_PREVIEW_FILTER: PreviewFilter = { query: "", status: "all" };

export interface PreviewPageIdentity {
  sessionId: string;
  filter: PreviewFilter;
}

interface LoadedPageState {
  page: PreviewPage;
  sessionId: string;
  filter: PreviewFilter;
}

export function toApiError(error: unknown): ApiError {
  return error instanceof ApiError
    ? error
    : new ApiError(0, "unexpected_error", error instanceof Error ? error.message : String(error));
}

/**
 * Loads preview pages while `active`; forgets them when the user leaves the preview.
 * A new `revision` (anything that changes the plan's result) reloads the first page.
 */
export function usePreview(api: ApiClient, sessionId: string | null, active: boolean, revision = "") {
  const [pageState, setPageState] = useState<LoadedPageState | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [filter, setFilterState] = useState<PreviewFilter>(DEFAULT_PREVIEW_FILTER);
  const filterRef = useRef<PreviewFilter>(DEFAULT_PREVIEW_FILTER);
  const latest = useRef(0);

  const load = useCallback(
    async (offset: number, override?: PreviewFilter, rowNumber?: number | null) => {
      if (!sessionId) return;
      const activeFilter = override ?? filterRef.current;
      // Only the latest request may update the page: an older one may describe an older plan.
      const ticket = ++latest.current;
      setLoading(true);
      setError(null);
      try {
        const hasFilter = activeFilter.query.trim() !== "" || activeFilter.status !== "all";
        const loaded =
          rowNumber != null
            ? await api.preview(sessionId, offset, PREVIEW_PAGE_SIZE, activeFilter, rowNumber)
            : hasFilter
              ? await api.preview(sessionId, offset, PREVIEW_PAGE_SIZE, activeFilter)
              : await api.preview(sessionId, offset, PREVIEW_PAGE_SIZE);
        if (ticket === latest.current) {
          setPageState({ page: loaded, sessionId, filter: activeFilter });
        }
      } catch (failure) {
        if (ticket === latest.current) setError(toApiError(failure));
      } finally {
        if (ticket === latest.current) setLoading(false);
      }
    },
    [api, sessionId],
  );

  const setFilter = useCallback(
    (next: PreviewFilter, rowNumber?: number | null) => {
      filterRef.current = next;
      setFilterState(next);
      void load(0, next, rowNumber);
    },
    [load],
  );

  useEffect(() => {
    if (!active) {
      setPageState(null);
      filterRef.current = DEFAULT_PREVIEW_FILTER;
      setFilterState(DEFAULT_PREVIEW_FILTER);
      return;
    }
    void load(0);
  }, [active, load, revision]);

  const page = pageState?.page ?? null;
  const pageIdentity: PreviewPageIdentity | null = pageState
    ? { sessionId: pageState.sessionId, filter: pageState.filter }
    : null;

  return { page, pageIdentity, loading, error, load, filter, setFilter };
}
