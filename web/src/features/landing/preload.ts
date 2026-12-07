/**
 * Gets the app ready while the visitor reads the landing: the server starts loading its
 * models at once, and the browser fetches the app's code when it is idle, so opening
 * /app does not wait for either.
 */

import { requestWarmUp } from "../../shared/api/warmUp";

const APP_PATH = "/app";

/** Every built asset (`/_astro/...`) the app page references: scripts, islands and styles. */
export function appAssetUrls(html: string): string[] {
  const found = new Set<string>();
  for (const match of html.matchAll(/(?:src|href|component-url|renderer-url|before-hydration-url)="(\/_astro\/[^"]+)"/g)) {
    found.add(match[1]);
  }
  return [...found];
}

function prefetch(url: string): void {
  const link = document.createElement("link");
  link.rel = "prefetch";
  link.href = url;
  if (url.endsWith(".css")) link.as = "style";
  else if (url.endsWith(".js")) link.as = "script";
  document.head.append(link);
}

function whenIdle(task: () => void): void {
  if ("requestIdleCallback" in window) window.requestIdleCallback(task, { timeout: 4000 });
  else setTimeout(task, 1500);
}

function savesData(): boolean {
  const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  return connection?.saveData === true;
}

export function preloadApp(): void {
  // The server only gets CPU for the model load while a request is open; keepalive lets the
  // request outlive a quick click into the app.
  void requestWarmUp(undefined, "", { keepalive: true });
  if (savesData()) return;
  whenIdle(() => {
    void fetch(APP_PATH, { credentials: "same-origin" })
      .then((response) => (response.ok ? response.text() : ""))
      .then((html) => appAssetUrls(html).forEach(prefetch))
      .catch(() => undefined);
  });
}
