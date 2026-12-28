/** A full page load: nothing of the signed-in session stays in memory. */
export function leaveToLanding(): void {
  window.location.assign("/");
}
