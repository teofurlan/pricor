import type { StoreItem, StoreItemId, StoreListRow, StoreMatchedPair, StoreReview, StoreUnmatchedItem, StoreUnmatchedRow } from "../../shared/api/types";
import { foldText } from "../../shared/lib/foldText";

/** A pair the shop should look at before trusting its new price. */
export function needsReview(pair: StoreMatchedPair): boolean {
  return pair.large_change || pair.barcode_differs || pair.promotion === "below_cost" || pair.promotion === "not_below_price";
}

/** The user's own yes or no for a new price. It holds only while the match and the price stay the same. */
export type Choices = ReadonlyMap<string, boolean>;
const choiceKey = ({ item, row, new_price }: StoreMatchedPair) => JSON.stringify([item.row_number, row.supplier_code, new_price]);

/** Whether the store's price would be another one. */
export const isChange = (pair: StoreMatchedPair) => pair.status === "up" || pair.status === "down" || pair.status === "new";

/** Every change goes in the store's file, except the ones to review: those wait for a yes. */
export const isIncluded = (pair: StoreMatchedPair, choices: Choices) => isChange(pair) && (choices.get(choiceKey(pair)) ?? !needsReview(pair));

export function choose(choices: Choices, pairs: StoreMatchedPair[], included: boolean): Choices {
  return new Map([...choices, ...pairs.map((pair): [string, boolean] => [choiceKey(pair), included])]);
}

/** The new prices the user approves, by row of the store's file. */
export function approvedPrices(review: StoreReview, choices: Choices): Record<number, string> {
  const prices: Record<number, string> = {};
  for (const pair of review.matched) if (pair.new_price !== null && isIncluded(pair, choices)) prices[pair.item.row_number] = pair.new_price;
  return prices;
}

/** "Remera (Talle: S, Color: Azul)": the name the shop knows the product or variant by. */
export function itemName(item: StoreItem): string {
  const variant = variantText(item);
  return variant ? `${item.name} (${variant})` : item.name;
}

export function variantText(item: StoreItemId): string {
  return item.variant.map(({ property, value }) => (property ? `${property}: ${value}` : value)).join(", ");
}

/** The store's products, ready to be searched, and what each one goes with today. */
export interface StoreCatalog {
  entries: Array<{ item: StoreItem; text: string }>;
  /** By row of the store's file: the code it is matched with, or null when that code is not in this list. */
  owners: Map<number, string | null>;
}

export function storeCatalog(review: StoreReview): StoreCatalog {
  const owners = new Map<number, string | null>(review.matched.map(({ item, row }) => [item.row_number, row.supplier_code]));
  for (const { item, reason } of review.unmatched_items) if (reason === "linked_code_not_in_list") owners.set(item.row_number, null);
  const items = [...review.matched, ...review.unmatched_items].map(({ item }) => item).sort((a, b) => a.row_number - b.row_number);
  return { entries: items.map((item) => ({ item, text: foldText(itemTexts(item).join(" ")) })), owners };
}

/** The products that mention every word typed, in any order. */
export function searchItems(catalog: StoreCatalog, query: string): StoreItem[] {
  const words = foldText(query).split(/\s+/).filter(Boolean);
  return catalog.entries.filter(({ text }) => words.every((word) => text.includes(word))).map(({ item }) => item);
}

/** A row of the list whose products are being chosen. */
export interface LinkTarget {
  code: string;
  description: string;
  linked: StoreItem[];
  /** The products its codes point to, offered before anything is typed. */
  candidates: StoreItem[];
  hasLinks: boolean;
}

const sameCode = (a: string, b: string) => foldText(a.trim()) === foldText(b.trim());
export const isLinked = (pair: StoreMatchedPair) => pair.matched_by.includes("link");

export function linkTarget(review: StoreReview, row: StoreListRow, candidates: StoreItem[] = []): LinkTarget {
  const linked = review.matched.filter((pair) => isLinked(pair) && pair.row.row_number === row.row_number).map(({ item }) => item);
  return {
    code: row.supplier_code, description: row.description, linked, candidates,
    hasLinks: linked.length > 0 || missingLinks(review, row.supplier_code).length > 0,
  };
}

/** The linked products of a code that left the store. Only their address is known. */
export function missingLinks(review: StoreReview, code: string): string[] {
  return review.missing_links
    .filter((link) => sameCode(link.supplier_code, code))
    .map((link) => (link.variant.length ? `${link.url_id} (${variantText(link)})` : link.url_id));
}

/** Codes on several rows of the list: a link says nothing about which of those rows sets the price. */
export function repeatedCodes(review: StoreReview): (code: string) => boolean {
  const rows = new Map<string, Set<number>>();
  const key = (code: string) => foldText(code.trim());
  for (const { row } of [...review.matched, ...review.unmatched_rows]) {
    const code = key(row.supplier_code);
    rows.set(code, (rows.get(code) ?? new Set()).add(row.row_number));
  }
  return (code) => (rows.get(key(code))?.size ?? 0) > 1;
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
