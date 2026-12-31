import type { CheapestChange, ComparisonBlocker, Language } from "../../shared/api/types";
import type { TextKey } from "../../shared/i18n";
import { savingPercent } from "./figures";

type Translate = (key: TextKey, values?: Record<string, string | number>) => string;

const REASON: Record<ComparisonBlocker, TextKey> = {
  missing_from_latest_list: "comparison.change.why.missing",
  ambiguous_code: "comparison.change.why.repeated",
  to_review: "comparison.change.why.review",
  zero_cost: "comparison.change.why.zero",
  no_exchange_rate: "comparison.change.why.noRate",
  units_not_convertible: "comparison.change.why.units",
};

/** Who is the cheapest now, and why it changed when it was not the price: otherwise, who was before. */
export function describeChange(change: CheapestChange, t: Translate, language: Language): { now: string; detail: string | null } {
  const { product, previous_cheapest: previous, lost } = change;
  const names = (suppliers: string[]) => new Intl.ListFormat(language).format(suppliers);
  const pct = savingPercent(product.suppliers, product.cheapest, language);
  const supplier = names(product.cheapest);

  let now: string;
  if (product.cheapest.length === 0) now = t("comparison.change.none");
  else if (product.cheapest.length > 1) now = t("comparison.change.tie", { suppliers: supplier });
  else if (pct === null) now = t("comparison.change.only", { supplier });
  else now = t("comparison.change.cheapest", { supplier, pct });

  if (lost && lost.blockers.length > 0) return { now, detail: t(REASON[lost.blockers[0]], { supplier: lost.supplier }) };
  if (previous.length === 0) return { now, detail: null };
  return { now, detail: t(previous.length > 1 ? "comparison.change.beforeTie" : "comparison.change.before", { suppliers: names(previous) }) };
}
