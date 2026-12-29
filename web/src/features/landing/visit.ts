import type { FunnelEvent } from "../../shared/api/types";

/** Set by the head script of `pages/index.astro` when an old link only passes through to the app. */
const LEAVING = "data-leaving";

/**
 * Counts one load of the landing page (`POST /events`), always without a group. A page the
 * browser loads in advance counts only once the visitor opens it. Fire-and-forget: a failed
 * count never reaches the visitor, and `keepalive` lets it outlive a quick click into the app.
 */
export function countLandingVisit(): void {
  if (document.documentElement.hasAttribute(LEAVING)) return;
  if ((document as Document & { prerendering?: boolean }).prerendering) {
    document.addEventListener("prerenderingchange", send, { once: true });
    return;
  }
  send();
}

function send(): void {
  const event: FunnelEvent = "landing_visit";
  void fetch("/events", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event, group: null }),
    keepalive: true,
  }).catch(() => undefined);
}
