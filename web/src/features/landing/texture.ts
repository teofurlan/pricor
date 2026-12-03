/**
 * Background texture of the landing: faint columns of prices on the page ground, the figures of
 * a supplier list, that answer the pointer a little. The base pattern scrolls with the page; a
 * small lens follows the pointer with a short ease and shows the figures a shade stronger, and the
 * cell under the pointer is marked, as a spreadsheet does.
 *
 * Nothing moves with reduced motion or on a touch screen: the figures stay still and faint.
 */

/** Spreadsheet cell, in CSS px: wide and short, like a price-list cell. */
export const CELL = { width: 128, height: 32 } as const;

// Wide enough that the pattern never repeats across a desktop screen.
const TILE = { columns: 10, rows: 30 } as const;

/**
 * Start of the cell that holds `position`, on a grid of `size` whose lines pass through `origin`.
 * Works on either axis.
 */
export function snapToCell(position: number, origin: number, size: number): number {
  return origin + Math.floor((position - origin) / size) * size;
}

/** Columns are centred on the page, so the figures sit symmetrically around the content. */
export function columnOrigin(width: number): number {
  return width / 2 - CELL.width / 2;
}

/** Deterministic prices in Argentine format (12.345,67), so the page looks the same on every visit. */
export function samplePrices(count: number, seed = 7): string[] {
  let state = seed;
  const next = () => {
    state = (state * 1103515245 + 12345) % 2147483648;
    return state / 2147483648;
  };
  return Array.from({ length: count }, () => {
    const cents = Math.round(next() * 99);
    const units = Math.round(10 ** (1 + next() * 4));
    const grouped = units.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    return `${grouped},${cents.toString().padStart(2, "0")}`;
  });
}

/** Paints the tile with the page's own figure face (a CSS background image could not load it). */
async function paintTile(layer: HTMLElement): Promise<void> {
  const font = '500 12px "Azeret Mono Variable"';
  try {
    await document.fonts.load(font);
  } catch {
    // The system monospace fallback still reads as figures.
  }
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const canvas = document.createElement("canvas");
  canvas.width = CELL.width * TILE.columns * ratio;
  canvas.height = CELL.height * TILE.rows * ratio;
  const context = canvas.getContext("2d");
  if (!context) return;
  context.scale(ratio, ratio);
  context.font = font;
  context.fillStyle = "#1d1d1f";
  context.textAlign = "right";
  context.textBaseline = "middle";
  samplePrices(TILE.columns * TILE.rows).forEach((price, index) => {
    const column = index % TILE.columns;
    const row = Math.floor(index / TILE.columns);
    context.fillText(price, (column + 1) * CELL.width - 16, row * CELL.height + CELL.height / 2);
  });
  layer.style.setProperty("--tile", `url(${canvas.toDataURL("image/png")})`);
}

export function initTexture(layer: HTMLElement): void {
  void paintTile(layer);
  const placeColumns = () => layer.style.setProperty("--origin-x", `${columnOrigin(layer.clientWidth)}px`);
  placeColumns();
  window.addEventListener("resize", placeColumns, { passive: true });

  const fine = window.matchMedia("(hover: hover) and (pointer: fine)");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");

  const lens = { x: 0, y: 0 };
  let client = { x: 0, y: 0 };
  let frame = 0;
  let placed = false;

  const render = () => {
    frame = 0;
    const box = layer.getBoundingClientRect();
    const x = client.x - box.left;
    const y = client.y - box.top;
    if (!placed) {
      lens.x = x;
      lens.y = y;
      placed = true;
    }
    // A short ease: the lens trails the pointer by a few frames, never more.
    lens.x += (x - lens.x) * 0.22;
    lens.y += (y - lens.y) * 0.22;
    layer.style.setProperty("--lens-x", `${lens.x.toFixed(1)}px`);
    layer.style.setProperty("--lens-y", `${lens.y.toFixed(1)}px`);
    layer.style.setProperty("--cell-x", `${snapToCell(x, columnOrigin(box.width), CELL.width)}px`);
    layer.style.setProperty("--cell-y", `${snapToCell(y, 0, CELL.height)}px`);
    if (Math.abs(x - lens.x) > 0.5 || Math.abs(y - lens.y) > 0.5) schedule();
  };
  const schedule = () => {
    if (!frame) frame = requestAnimationFrame(render);
  };

  const onMove = (event: PointerEvent) => {
    if (event.pointerType !== "mouse" && event.pointerType !== "pen") return;
    client = { x: event.clientX, y: event.clientY };
    layer.classList.add("is-aware");
    schedule();
  };
  const onScroll = () => {
    if (placed) schedule();
  };
  const onLeave = () => layer.classList.remove("is-aware");

  // The lens answers the pointer only while there is a fine pointer and motion is welcome. Either
  // preference can change with the page open; the still figures stay in every case.
  let listening = false;
  const follow = () => {
    const allowed = fine.matches && !still.matches;
    if (allowed === listening) return;
    listening = allowed;
    if (allowed) {
      window.addEventListener("pointermove", onMove, { passive: true });
      window.addEventListener("scroll", onScroll, { passive: true });
      document.documentElement.addEventListener("pointerleave", onLeave);
      return;
    }
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("scroll", onScroll);
    document.documentElement.removeEventListener("pointerleave", onLeave);
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    placed = false;
    layer.classList.remove("is-aware");
  };
  fine.addEventListener("change", follow);
  still.addEventListener("change", follow);
  follow();
}
