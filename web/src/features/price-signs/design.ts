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

export type SignColor = "red" | "black";

export interface Design {
  layout: Layout;
  /** Text of the strip above the product; empty prints no strip. */
  band: string;
  color: SignColor;
}

/** More than this makes the browser's print dialog slow enough to look broken. */
export const MAX_SIGNS = 600;

export function pagesOf(products: readonly Product[], { columns, rows }: Layout): Product[][] {
  const size = columns * rows;
  return Array.from({ length: Math.ceil(products.length / size) }, (_, page) =>
    products.slice(page * size, (page + 1) * size),
  );
}
