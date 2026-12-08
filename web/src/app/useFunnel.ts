import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiClient, EventsApiClient } from "../shared/api/client";
import type { FunnelEvent } from "../shared/api/types";
import { captureGroup, storedGroup } from "../shared/lib/group";

/** Funnel events are fire-and-forget and never reach the user; the visit is counted once per mount. */
export function useFunnel(api: ApiClient) {
  // The group a tester's link names.
  const [group] = useState(captureGroup);
  const eventsApi = typeof (api as Partial<EventsApiClient>).recordEvent === "function" ? (api as ApiClient & EventsApiClient) : null;
  const track = useCallback((event: FunnelEvent) => {
    if (!eventsApi) return;
    try {
      eventsApi.recordEvent(event, group ?? storedGroup()).catch(() => undefined);
    } catch {
      // Never let the record get in the way of the flow.
    }
  }, [eventsApi, group]);
  const visitSent = useRef(false);
  useEffect(() => {
    if (visitSent.current) return;
    visitSent.current = true;
    track("visit");
  }, [track]);
  return track;
}
