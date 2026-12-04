/** Persistence for the one-time post-export sign-in nudge in hosted anonymous mode. */

export const EXPORT_NUDGE_DISMISSED_KEY = "pricor.exportSignInNudgeDismissed";

export function isExportSignInNudgeDismissed(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(EXPORT_NUDGE_DISMISSED_KEY) === "1";
  } catch {
    return false;
  }
}

export function dismissExportSignInNudge(): void {
  try {
    if (typeof localStorage !== "undefined") {
      localStorage.setItem(EXPORT_NUDGE_DISMISSED_KEY, "1");
    }
  } catch {
    // Private browsing or blocked storage: caller tracks dismissal in memory for this session.
  }
}
