import { onDismiss } from "../../shared/lib/dismiss";

/** Opens the section links from a button on narrow screens. CSS shows them in a row on wide ones. */
export function initSectionMenu(scope: ParentNode = document): void {
  const nav = scope.querySelector<HTMLElement>("[data-sections]");
  const key = nav?.querySelector<HTMLButtonElement>("[data-sections-key]");
  if (!nav || !key) return;

  let stopWatching: (() => void) | null = null;
  const show = (open: boolean) => {
    key.setAttribute("aria-expanded", String(open));
    stopWatching?.();
    stopWatching = open ? onDismiss(nav, (byKey) => { show(false); if (byKey) key.focus(); }) : null;
  };
  key.addEventListener("click", () => show(key.getAttribute("aria-expanded") !== "true"));
  for (const link of nav.querySelectorAll("a")) link.addEventListener("click", () => show(false));
}
