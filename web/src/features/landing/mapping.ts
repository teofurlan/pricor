/**
 * The mapping example follows the scroll in steps: a curved wire grows from one more supplier
 * column down to the store's column it feeds, and the last step prints the resulting cost.
 * Wires are drawn from the real position of each column, so they follow any layout. Scrolling back
 * undoes the steps; CSS transitions start from the current value, so a step can reverse
 * mid-way. Without JavaScript, on small or short screens and with reduced motion, the
 * finished mapping is shown as a static figure.
 */

export const LIVE_QUERY = "(min-width: 721px) and (min-height: 540px) and (prefers-reduced-motion: no-preference)";

/** How far the visitor has scrolled through a section taller than the viewport, from 0 to 1. */
export function scrollProgress(top: number, height: number, viewportHeight: number): number {
  const travel = height - viewportHeight;
  if (travel <= 0) return top <= 0 ? 1 : 0;
  return Math.min(1, Math.max(0, -top / travel));
}

/**
 * Where the stage sticks, in px from the top of the viewport (0 or negative). A stage taller
 * than the viewport scrolls on until its bottom shows, but never so far that the supplier
 * lists slide under the top bar.
 */
export function pinOffset(stageHeight: number, viewportHeight: number, barHeight: number, listsTop: number): number {
  return Math.min(0, Math.max(viewportHeight - stageHeight, barHeight - listsTop));
}

/** The step shown for a progress: 0 before anything connects, `steps` once all are done. */
export function stepFor(progress: number, steps: number): number {
  return Math.min(steps, Math.floor(progress * (steps + 1)));
}

export interface Point {
  x: number;
  y: number;
}

/** A vertical S-curve from `a` (bottom of a supplier column) to `b` (top of a store column). */
export function wirePath(a: Point, b: Point): string {
  const middle = (a.y + b.y) / 2;
  return `M ${a.x} ${a.y} C ${a.x} ${middle}, ${b.x} ${middle}, ${b.x} ${b.y}`;
}

/** The point at `t` (0 to 1) along the curve drawn by `wirePath`. */
export function pointOnWire(a: Point, b: Point, t: number): Point {
  const middle = (a.y + b.y) / 2;
  const u = 1 - t;
  const ease = 3 * u * t * t + t * t * t; // weight of the end point for both coordinates
  return {
    x: a.x + (b.x - a.x) * ease,
    y: u * u * u * a.y + 3 * u * u * t * middle + 3 * u * t * t * middle + t * t * t * b.y,
  };
}

function layoutTree(tree: HTMLElement): void {
  const box = tree.getBoundingClientRect();
  const svg = tree.querySelector<SVGSVGElement>(".tree__wires");
  if (!svg || box.width === 0) return;
  svg.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
  const anchor = (selector: string, edge: "top" | "bottom"): Point | null => {
    const node = tree.querySelector<HTMLElement>(selector)?.getBoundingClientRect();
    if (!node) return null;
    return { x: node.left - box.left + node.width / 2, y: (edge === "top" ? node.top : node.bottom) - box.top };
  };
  const ends = new Map<string, [Point, Point]>();
  for (const wire of tree.querySelectorAll<SVGPathElement>(".tree__wire")) {
    const a = anchor(`[data-node="from-${wire.dataset.from}"]`, "bottom");
    const b = anchor(`[data-node="to-${wire.dataset.to}"]`, "top");
    if (!a || !b) continue;
    ends.set(wire.dataset.from ?? "", [a, b]);
    wire.setAttribute("d", wirePath(a, b));
    wire.style.setProperty("--length", String(Math.ceil(wire.getTotalLength?.() ?? 0)));
  }
  for (const ask of tree.querySelectorAll<HTMLElement>(".tree__ask")) {
    const pair = ends.get(ask.dataset.onWire ?? "");
    if (!pair) continue;
    const point = pointOnWire(pair[0], pair[1], Number(ask.dataset.t ?? 0.5));
    const half = ask.offsetWidth / 2;
    ask.style.left = `${Math.min(Math.max(point.x, half), box.width - half)}px`;
    ask.style.top = `${point.y}px`;
  }
  tree.classList.add("is-laid");
}

export function initMapping(section: HTMLElement): void {
  const tree = section.querySelector<HTMLElement>("[data-tree]");
  if (tree) {
    new ResizeObserver(() => layoutTree(tree)).observe(tree);
    void document.fonts?.ready.then(() => layoutTree(tree));
  }

  const parts = [...section.querySelectorAll<HTMLElement>("[data-at]")];
  const steps = Math.max(0, ...parts.map((part) => Number(part.dataset.at)));
  const live = window.matchMedia(LIVE_QUERY);
  let frame = 0;
  let shown = -1;

  const page = section.closest<HTMLElement>(".landing");

  const stage = section.querySelector<HTMLElement>(".mapping__stage");
  const sources = section.querySelector<HTMLElement>(".tree__sources");
  const bar = page?.querySelector<HTMLElement>(".topbar");

  function render(): void {
    frame = 0;
    const stageBox = stage?.getBoundingClientRect();
    const stageHeight = stageBox?.height || window.innerHeight;
    const listsTop = stageBox && sources ? sources.getBoundingClientRect().top - stageBox.top : 0;
    const pin = pinOffset(stageHeight, window.innerHeight, bar?.offsetHeight ?? 0, listsTop);
    section.style.setProperty("--pin", `${pin}px`);
    section.style.setProperty("--stage-height", `${stageHeight}px`);
    const box = section.getBoundingClientRect();
    // While the stage is pinned, the page's moving decoration holds still with it.
    page?.classList.toggle("is-pinned", live.matches && box.top <= pin && box.bottom >= pin + stageHeight);
    const step = stepFor(scrollProgress(box.top - pin, box.height, stageHeight), steps);
    if (step === shown) return;
    shown = step;
    for (const part of parts) part.classList.toggle("is-on", Number(part.dataset.at) <= step);
    section.classList.toggle("is-done", step === steps);
  }

  function onScroll(): void {
    if (frame === 0) frame = window.requestAnimationFrame(render);
  }

  function apply(): void {
    section.classList.toggle("is-live", live.matches);
    if (tree) layoutTree(tree);
    shown = -1;
    if (live.matches) {
      render();
      window.addEventListener("scroll", onScroll, { passive: true });
      window.addEventListener("resize", onScroll, { passive: true });
      void document.fonts?.ready.then(onScroll);
    } else {
      page?.classList.remove("is-pinned");
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    }
  }

  live.addEventListener("change", apply);
  apply();
}
