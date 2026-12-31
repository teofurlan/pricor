import type { ComparedProduct, FoundProduct, Language, Presentation } from "../../shared/api/types";
import { decimalMark } from "../../shared/lib/decimalText";
import type { Coverage } from "./CoverageFields";
import { parseQuantity } from "./figures";

/** What the user is adding: a product, one more supplier to it, or another row for one it has. */
export type AddTarget =
  | { kind: "product" }
  | { kind: "supplier"; product: ComparedProduct }
  | { kind: "row"; product: ComparedProduct; supplier: string };

/** A row the user said is the product, with what its cost covers. */
export interface Pick extends Coverage {
  row: FoundProduct;
  equivalent: boolean;
}

export function pickRow(row: FoundProduct, equivalent: boolean, language: Language): Pick {
  return {
    row,
    equivalent,
    quantity: row.proposed?.quantity.replace(".", decimalMark(language)) ?? "",
    unit: row.proposed?.unit ?? "piece",
  };
}

/**
 * The picks after the user's answer about `row`, or after taking it back with null. A new product has
 * one row per supplier; one that exists gets a single row.
 */
export function withAnswer(
  picks: Pick[], row: FoundProduct, equivalent: boolean | null, language: Language, isNew: boolean,
): Pick[] {
  const before = picks.find((item) => sameRow(item.row, row));
  if (equivalent !== null && before) {
    return picks.map((item) => (item === before ? { ...item, equivalent } : item)); // keeps the typed units
  }
  const others = isNew ? picks.filter((item) => !sameSupplier(item.row.supplier, row.supplier)) : [];
  return equivalent === null ? others : [...others, pickRow(row, equivalent, language)];
}

export const withCoverage = (picks: Pick[], pick: Pick, coverage: Coverage) =>
  picks.map((item) => (sameRow(item.row, pick.row) ? { ...item, ...coverage } : item));

/** The description saved is the one the user read. */
export const toPresentation = ({ row, equivalent, quantity, unit }: Pick): Presentation => ({
  supplier: row.supplier,
  supplier_code: row.supplier_code,
  description: row.cost.description,
  quantity: quantity.trim(),
  unit,
  equivalent,
});

export const isCovered = (pick: Pick) => parseQuantity(pick.quantity) === "valid";

const supplierKey = (name: string) => name.normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase();

/** Whether two names are the same supplier, as the server tells them apart (`lookup_key`). */
export const sameSupplier = (one: string, other: string) => supplierKey(one) === supplierKey(other);

export const sameRow = (one: FoundProduct, other: FoundProduct) =>
  one.cost.import_id === other.cost.import_id && one.cost.row_number === other.cost.row_number;

/** The suppliers that `product` does not have yet. */
export const missingSuppliers = (product: ComparedProduct, suppliers: string[]) =>
  suppliers.filter((name) => !product.suppliers.some(({ presentation }) => sameSupplier(presentation.supplier, name)));

/** The row that the other suppliers' rows are looked for with, and judged against. */
export interface Reference {
  supplier: string;
  supplier_code: string;
  description: string;
}

export function referenceOf(target: AddTarget, first: Pick | undefined): Reference | null {
  if (target.kind === "product") {
    return first ? { supplier: first.row.supplier, supplier_code: first.row.supplier_code, description: first.row.cost.description } : null;
  }
  const line = target.product.suppliers.find(({ cost, presentation }) =>
    cost !== null && !(target.kind === "row" && sameSupplier(presentation.supplier, target.supplier)));
  return line?.cost
    ? { supplier: line.presentation.supplier, supplier_code: line.presentation.supplier_code, description: line.cost.description }
    : null;
}
