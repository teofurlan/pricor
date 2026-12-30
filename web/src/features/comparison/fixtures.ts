import type { ComparedLine, ComparedProduct, ComparisonRate, ComparisonTable } from "../../shared/api/types";

/** Test data: one supplier's line whose list prices the same units it is compared in. */
export function line(supplier: string, cost: string | null, more: Partial<ComparedLine> = {}): ComparedLine {
  return {
    presentation: {
      supplier,
      supplier_code: `${supplier}-1`,
      description: "Cinta aisladora 20 m",
      quantity: "1",
      unit: "piece",
      equivalent: false,
    },
    cost: cost === null ? null : {
      import_id: `import-${supplier}`,
      file_name: `lista-${supplier}.xlsx`,
      row_number: 48,
      listed_at: "2026-12-12T15:00:00Z",
      description: "Cinta aisladora 20 m",
      unit_cost_net: cost,
      currency: "ARS",
    },
    repeated_rows: [],
    unit_cost: cost,
    currency: cost === null ? null : "ARS",
    comparable_cost: cost,
    old_list: false,
    blockers: [],
    ...more,
  };
}

export function product(suppliers: ComparedLine[], more: Partial<ComparedProduct> = {}): ComparedProduct {
  return { id: "p1", name: "Cinta aisladora", currency: "ARS", unit: "piece", cheapest: [], tie: false, suppliers, ...more };
}

export function rate(more: Partial<ComparisonRate> = {}): ComparisonRate {
  return {
    from: "USD",
    to: "ARS",
    rate_type: "oficial",
    side: "venta",
    error: null,
    snapshot: {
      rate: "1550", rate_type: "oficial", side: "venta", source: "dolarapi",
      quoted_at: "2026-12-30T15:00:00Z", date: "2026-12-30", stale: false,
    },
    ...more,
  };
}

export function table(products: ComparedProduct[], exchange_rate: ComparisonRate | null = null): ComparisonTable {
  return { exchange_rate, products };
}
