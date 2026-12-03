/**
 * The mapping example follows the scroll in steps: each step connects one more supplier
 * column to the store's column, and the last one prints the resulting cost. Scrolling back
 * undoes the steps; CSS transitions start from the current value, so a step can reverse
 * mid-way. Without JavaScript, on small or short screens and with reduced motion, the
 * finished mapping is shown as a static figure.
 */

export const LIVE_QUERY = "(min-width: 721px) and (min-height: 760px) and (prefers-reduced-motion: no-preference)";

/** How far the visitor has scrolled through a section taller than the viewport, from 0 to 1. */
export function scrollProgress(top: number, height: number, viewportHeight: number): number {
  const travel = height - viewportHeight;
  if (travel <= 0) return top <= 0 ? 1 : 0;
  return Math.min(1, Math.max(0, -top / travel));
}

/** The step shown for a progress: 0 before anything connects, `steps` once all are done. */
export function stepFor(progress: number, steps: number): number {
  return Math.min(steps, Math.floor(progress * (steps + 1)));
}

export function initMapping(section: HTMLElement): void {
  const parts = [...section.querySelectorAll<HTMLElement>("[data-at]")];
  const steps = Math.max(0, ...parts.map((part) => Number(part.dataset.at)));
  const live = window.matchMedia(LIVE_QUERY);
  let frame = 0;
  let shown = -1;

  function render(): void {
    frame = 0;
    const box = section.getBoundingClientRect();
    const step = stepFor(scrollProgress(box.top, box.height, window.innerHeight), steps);
    if (step === shown) return;
    shown = step;
    for (const part of parts) part.classList.toggle("is-on", Number(part.dataset.at) <= step);
  }

  function onScroll(): void {
    if (frame === 0) frame = window.requestAnimationFrame(render);
  }

  function apply(): void {
    section.classList.toggle("is-live", live.matches);
    shown = -1;
    if (live.matches) {
      render();
      window.addEventListener("scroll", onScroll, { passive: true });
      window.addEventListener("resize", onScroll, { passive: true });
    } else {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    }
  }

  live.addEventListener("change", apply);
  apply();
}
