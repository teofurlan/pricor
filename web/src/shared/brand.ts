/**
 * The Pricor symbol: four supplier lists, each starting its own way, that converge into one
 * line (the store's format). Shared by the landing (Astro) and the app (React) so both draw
 * the same geometry; the SVG files in public/brand/ are generated from the same numbers.
 */

export const SYMBOL_VIEWBOX = "0 0 32 32";

/** Incoming strands (the suppliers' lists), drawn from their top to the join point. */
export const SYMBOL_STRANDS: readonly string[] = [
  "M3.5 7 C3.5 14.44 16 15.4 16 19",
  "M12 3 C12 12.92 16 14.2 16 19",
  "M20 5.5 C20 13.87 16 14.95 16 19",
  "M28.5 2.5 C28.5 12.73 16 14.05 16 19",
];

/** The single outgoing stroke (the store's format). */
export const SYMBOL_STEM = "M16 19 L16 28.5";

export const SYMBOL_STRAND_WIDTH = 2.3;
export const SYMBOL_STEM_WIDTH = 3.8;

export type SymbolTone = "light" | "dark" | "ember";

/** Strand top color, strand bottom color and stem color for each kind of ground. */
export const SYMBOL_TONES: Record<SymbolTone, { from: string; to: string; stem: string }> = {
  light: { from: "#ea5a1d", to: "#0062cc", stem: "#0062cc" },
  dark: { from: "#ff8a4c", to: "#6aaeff", stem: "#6aaeff" },
  ember: { from: "#ffd2b0", to: "#ffffff", stem: "#ffffff" },
};
