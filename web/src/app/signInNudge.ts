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

export const SIGNED_IN_KEY = "pricor.signedIn";

/** Whether this browser last opened the app with an account. Only a hint for the layout: the server decides who is signed in. */
export function wasSignedIn(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(SIGNED_IN_KEY) === "1";
  } catch {
    return false;
  }
}

export function rememberSignedIn(signedIn: boolean): void {
  try {
    if (typeof localStorage === "undefined") return;
    if (signedIn) localStorage.setItem(SIGNED_IN_KEY, "1");
    else localStorage.removeItem(SIGNED_IN_KEY);
  } catch {
    // Blocked storage: the strip's space is reserved on every load, as for a first visit.
  }
}
