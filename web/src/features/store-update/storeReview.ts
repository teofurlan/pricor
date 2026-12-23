import type { StoreItem, StoreMatchedPair, StoreReview, StoreUnmatchedItem, StoreUnmatchedRow } from "../../shared/api/types";
import { foldText } from "../../shared/lib/foldText";

/** A pair the shop should look at before trusting its new price. */
export function needsReview(pair: StoreMatchedPair): boolean {
  return pair.large_change || pair.barcode_differs || pair.promotion === "below_cost" || pair.promotion === "not_below_price";
}

/** "Remera (Talle: S, Color: Azul)": the name the shop knows the product or variant by. */
export function itemName(item: StoreItem): string {
  const variant = variantText(item);
  return variant ? `${item.name} (${variant})` : item.name;
}

export function variantText(item: StoreItem): string {
  return item.variant.map(({ property, value }) => (property ? `${property}: ${value}` : value)).join(", ");
}

const itemTexts = (item: StoreItem) => [item.sku, item.barcode, itemName(item)];

/** The parts of a review that mention what was typed, by code or by either name. */
export function filterReview(review: StoreReview, query: string): Pick<StoreReview, "matched" | "unmatched_rows" | "unmatched_items"> {
  const needle = foldText(query.trim());
  if (!needle) return review;
  const hit = (texts: Array<string | null>) => texts.some((text) => text !== null && foldText(text).includes(needle));
  const rowTexts = ({ row }: StoreMatchedPair | StoreUnmatchedRow) => [row.supplier_code, row.barcode, row.description];
  return {
    matched: review.matched.filter((pair) => hit([...rowTexts(pair), ...itemTexts(pair.item)])),
    unmatched_rows: review.unmatched_rows.filter((entry) => hit([...rowTexts(entry), ...entry.candidates.flatMap(itemTexts)])),
    unmatched_items: review.unmatched_items.filter(({ item }: StoreUnmatchedItem) => hit(itemTexts(item))),
  };
}
