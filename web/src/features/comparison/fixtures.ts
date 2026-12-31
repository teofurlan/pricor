import type {
  CandidateComment, CheapestChange, ComparedLine, ComparedProduct, ComparisonRate, ComparisonTable, ProductCandidate, ProductCandidates, ProductMatch,
} from "../../shared/api/types";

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
  return { id: "p1", name: "Cinta aisladora", currency: "ARS", unit: "piece", cheapest: [], tie: false, saving_percent: null, suppliers, ...more };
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

/** What a list of Beta changes: it is now cheaper than Alfa, unless `more` says otherwise. */
export function cheapestChange(more: Partial<CheapestChange> = {}): CheapestChange {
  return {
    import_id: "import-Beta",
    supplier: "Beta",
    listed_at: "2026-12-30T15:00:00Z",
    previous_cheapest: ["Alfa"],
    lost: null,
    product: product([line("Alfa", "870"), line("Beta", "855")], { cheapest: ["Beta"], saving_percent: "1.7" }),
    ...more,
  };
}

/** A row of the latest approved list of `supplier`, as a search returns it. */
export function found(supplier: string, more: Partial<ProductMatch> = {}): ProductMatch {
  return {
    supplier,
    supplier_code: `${supplier}-1`,
    cost: line(supplier, "870").cost!,
    proposed: { quantity: "1", unit: "piece" },
    repeated_code: false,
    ...more,
  };
}

export function candidate(supplier: string, more: Partial<ProductCandidate> = {}): ProductCandidate {
  const { repeated_code: _, ...row } = found(supplier);
  return { ...row, reasons: ["text"], differences: { product: [], candidate: [] }, ...more };
}

/** What the lists give for the row of `reference`. */
export function suggested(reference: string, candidates: ProductCandidate[], version = "v1"): ProductCandidates {
  return { version, product: found(reference), candidates };
}

/** What the model says of the row of `candidate(supplier)`. */
export function comment(supplier: string, differences: CandidateComment["differences"]): CandidateComment {
  const { import_id, row_number } = candidate(supplier).cost;
  return { import_id, row_number, differences };
}
