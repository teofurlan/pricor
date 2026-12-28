import type { Product } from "./table";

export interface Layout {
  id: "a4" | "half" | "eighth" | "shelf";
  columns: number;
  rows: number;
}

export const LAYOUTS: readonly Layout[] = [
  { id: "a4", columns: 1, rows: 1 },
  { id: "half", columns: 1, rows: 2 },
  { id: "eighth", columns: 2, rows: 4 },
  { id: "shelf", columns: 3, rows: 8 },
];

export const PRESET_COLORS = ["red", "black"] as const;

/** A preset, or any colour the store picks. */
export type SignColor = (typeof PRESET_COLORS)[number] | `#${string}`;

export interface Design {
  layout: Layout;
  /** Text of the strip above the product; empty prints no strip. */
  band: string;
  color: SignColor;
}

/** White or near-black, whichever reads better on the colour behind it. */
export function inkOn(color: `#${string}`): "#fff" | "#111" {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const channel = parseInt(color.slice(at, at + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return luminance > 0.19 ? "#111" : "#fff";
}

/** More than this makes the browser's print dialog slow enough to look broken. */
export const MAX_SIGNS = 600;

export function pagesOf(products: readonly Product[], { columns, rows }: Layout): Product[][] {
  const size = columns * rows;
  return Array.from({ length: Math.ceil(products.length / size) }, (_, page) =>
    products.slice(page * size, (page + 1) * size),
  );
}
