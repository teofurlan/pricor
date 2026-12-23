import { useId, useMemo, useState, type ReactNode } from "react";
import type { Language, StoreMatchedPair, StorePricing, StoreReview, StoreUnmatchedItem, StoreUnmatchedRow } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { formatFigure, formatInteger } from "../../shared/lib/decimalText";
import { signedPercent } from "../../shared/lib/percent";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeFigure } from "../../shared/ui/atoms/TapeFigure";
import { LimitedSection } from "../../shared/ui/molecules/LimitedSection";
import { filterReview, itemName, needsReview, variantText } from "./storeReview";

interface Props {
  review: StoreReview;
  /** What changes the pricing; absent when it was fixed at signing. */
  pricingControls?: ReactNode;
  actions: ReactNode;
}

const money = (value: string | null, language: Language) => (value === null ? "" : formatFigure(value, language));
/** Percentages arrive as exact text ("21.00"): only their useless zeros are dropped. */
const percent = (value: string, language: Language) => money(value.includes(".") ? value.replace(/\.?0+$/, "") : value, language);

function PricingLine({ pricing }: { pricing: StorePricing }) {
  const { t, language } = useI18n();
  if (pricing.markup_percent === null) return null;
  const markup = `store.pricing.markup${pricing.markup_from ? `.${pricing.markup_from}` : ""}` as TextKey;
  const parts = [
    t(markup, { pct: percent(pricing.markup_percent, language) }),
    pricing.vat_percent === null ? t("store.pricing.noVat") : t("store.pricing.vat", { pct: percent(pricing.vat_percent, language) }),
  ];
  if (pricing.round_up_to !== null) parts.push(t("store.pricing.round", { step: formatInteger(pricing.round_up_to, language) }));
  return <p>{parts.join(" ")}</p>;
}

function Notes({ pair }: { pair: StoreMatchedPair }) {
  const { t, language } = useI18n();
  const promotional = money(pair.item.promotional_price, language);
  const alerts: string[] = [];
  if (pair.large_change) alerts.push(t("store.note.large"));
  if (pair.barcode_differs) alerts.push(t("store.note.barcode"));
  if (pair.promotion === "below_cost") alerts.push(t("store.note.promotion.belowCost", { price: promotional, cost: money(pair.cost, language) }));
  if (pair.promotion === "not_below_price") alerts.push(t("store.note.promotion.notBelowPrice", { price: promotional }));
  const quiet: string[] = [];
  if (pair.no_price_reason) quiet.push(t(`store.noPrice.${pair.no_price_reason}`, { currency: pair.row.currency }));
  if (pair.promotion === "active") quiet.push(t("store.note.promotion.active", { price: promotional }));
  return (
    <>
      {alerts.map((text) => <span key={text} className="store-note store-note--alert">{text}</span>)}
      {quiet.map((text) => <span key={text} className="store-note">{text}</span>)}
    </>
  );
}

function PairTable({ pairs }: { pairs: StoreMatchedPair[] }) {
  const { t, language } = useI18n();
  return (
    <table className="table table--report table--store">
      <thead>
        <tr>
          <th scope="col" className="col--code">{t("report.col.code")}</th>
          <th scope="col" className="col--product">{t("store.col.product")}</th>
          <th scope="col" className="num col--price">{t("store.col.today")}</th>
          <th scope="col" className="num col--price">{t("store.col.new")}</th>
          <th scope="col" className="num col--percent">{t("report.col.percent")}</th>
          <th scope="col">{t("store.col.notes")}</th>
        </tr>
      </thead>
      <tbody>
        {pairs.map((pair) => {
          const direction = pair.status === "up" ? " num--increase" : pair.status === "down" ? " num--negative" : "";
          const variant = variantText(pair.item);
          return (
            <tr key={pair.item.row_number} className={needsReview(pair) ? "row--anomaly" : undefined}>
              <th scope="row">{pair.row.supplier_code}</th>
              <td>
                <span className="store-product">{pair.item.name}</span>
                {variant && <span className="store-product__variant">{variant}</span>}
                <span className="store-product__list">{t("store.inList", { name: pair.row.description })}</span>
              </td>
              <td className="num" data-label={t("store.col.today")}>{money(pair.item.price, language)}</td>
              <td className={`num${direction}`} data-label={t("store.col.new")}>{money(pair.new_price, language)}</td>
              <td className={`num${direction}`} data-label={t("report.col.percent")}>{pair.change_pct === null ? "" : formatFigure(signedPercent(pair.change_pct), language)}</td>
              <td><Notes pair={pair} /></td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function UnmatchedRows({ entries }: { entries: StoreUnmatchedRow[] }) {
  const { t } = useI18n();
  return (
    <table className="table table--report table--store">
      <thead>
        <tr>
          <th scope="col" className="col--code">{t("report.col.code")}</th>
          <th scope="col" className="col--product">{t("report.col.description")}</th>
          <th scope="col">{t("store.col.reason")}</th>
        </tr>
      </thead>
      <tbody>
        {entries.map((entry) => (
          <tr key={entry.row.row_number}>
            <th scope="row">{entry.row.supplier_code}</th>
            <td>{entry.row.description}</td>
            <td>{t(`store.row.${entry.reason}`, { names: entry.candidates.map(itemName).join(", ") })}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function UnmatchedItems({ entries }: { entries: StoreUnmatchedItem[] }) {
  const { t, language } = useI18n();
  return (
    <table className="table table--report table--store">
      <thead>
        <tr>
          <th scope="col" className="col--code">{t("store.col.sku")}</th>
          <th scope="col" className="col--product">{t("store.col.product")}</th>
          <th scope="col" className="num col--price">{t("store.col.today")}</th>
          <th scope="col">{t("store.col.reason")}</th>
        </tr>
      </thead>
      <tbody>
        {entries.map(({ item, reason }) => (
          <tr key={item.row_number}>
            <th scope="row">{item.sku}</th>
            <td>{itemName(item)}</td>
            <td className="num" data-label={t("store.col.today")}>{money(item.price, language)}</td>
            <td>{t(`store.item.${reason}`)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const STATUS_SECTIONS = ["up", "down", "new", "no_price", "same"] as const;

/** What the signed list would change in the store: a summary, what needs a look, then every group. */
export function StoreReviewView({ review, pricingControls, actions }: Props) {
  const { t, language } = useI18n();
  const [query, setQuery] = useState("");
  const searchId = useId();
  const shown = useMemo(() => filterReview(review, query), [review, query]);
  const { summary, pricing } = review;
  const toReview = shown.matched.filter(needsReview);
  const empty = shown.matched.length + shown.unmatched_rows.length + shown.unmatched_items.length === 0;
  const count = (value: number) => formatInteger(value, language);

  const lines = [
    { mark: "↑", label: t("store.sum.up"), value: summary.up, tone: " report__summary-line--increase" },
    { mark: "↓", label: t("store.sum.down"), value: summary.down, tone: " report__summary-line--negative" },
    { mark: "◇", label: t("store.sum.same"), value: summary.same },
    ...(summary.new > 0 ? [{ mark: "+", label: t("store.sum.new"), value: summary.new }] : []),
    ...(summary.no_price > 0 ? [{ mark: "#", label: t("store.sum.noPrice"), value: summary.no_price }] : []),
    { mark: "−", label: t("store.sum.unmatchedRows"), value: summary.unmatched_rows },
    { mark: "−", label: t("store.sum.unmatchedItems"), value: summary.unmatched_items },
    { mark: "✱", label: t("store.sum.review"), value: review.matched.filter(needsReview).length, tone: " report__summary-line--total" },
  ];

  return (
    <div className="stack report">
      <div className="report__overview">
        <section className="tape report__summary" aria-label={t("store.summary")}>
          <h2 className="report__headline">{t("store.summary")}</h2>
          <ol className="report__summary-list">
            {lines.map((line) => (
              <li key={line.label} className={`report__summary-line${line.tone ?? ""}`}>
                <span aria-hidden="true">{line.mark}</span>
                <span className="report__summary-label">{line.label}</span>
                <TapeFigure className="report__summary-value" language={language} value={line.value} fracWidth={0} />
              </li>
            ))}
          </ol>
          <div className="tape__tear" aria-hidden="true" />
        </section>
        <div className="report__tools">
          <p>{t("store.readOnly")}</p>
          {pricing.markup_percent === null ? (
            <div className="notice">
              <p className="notice__title">{t("store.noMarkup.title")}</p>
              <p>{t("store.noMarkup.body")}</p>
            </div>
          ) : (
            <div className="store-pricing">
              <PricingLine pricing={pricing} />
              {pricing.frozen && <p className="hint">{t("store.pricing.frozen")}</p>}
            </div>
          )}
          {pricingControls && <div className="store-pricing__controls">{pricingControls}</div>}
          <div className="actions">{actions}</div>
          <div className="filter-bar report__search" role="search">
            <div className="filter-bar__search">
              <label className="sr-only" htmlFor={searchId}>{t("store.search")}</label>
              <input
                id={searchId}
                type="search"
                value={query}
                placeholder={t("report.search.placeholder")}
                autoComplete="off"
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            {query.trim() !== "" && <Button variant="quiet" onClick={() => setQuery("")}>{t("preview.filter.clear")}</Button>}
          </div>
        </div>
      </div>

      {empty && query.trim() !== "" && <p className="empty-state">{t("store.search.empty", { query: query.trim() })}</p>}
      {toReview.length > 0 && (
        <LimitedSection title={t("store.review", { count: count(toReview.length) })} lede={t("store.review.lede")} count={toReview.length}>
          {(visible) => <PairTable pairs={toReview.slice(0, visible)} />}
        </LimitedSection>
      )}
      {STATUS_SECTIONS.map((status) => {
        const pairs = shown.matched.filter((pair) => pair.status === status);
        return pairs.length > 0 && (
          <LimitedSection key={status} title={t(`store.status.${status}`, { count: count(pairs.length) })} count={pairs.length}>
            {(visible) => <PairTable pairs={pairs.slice(0, visible)} />}
          </LimitedSection>
        );
      })}
      {shown.unmatched_rows.length > 0 && (
        <LimitedSection
          title={t("store.unmatchedRows", { count: count(shown.unmatched_rows.length) })}
          lede={t("store.unmatchedRows.lede")}
          count={shown.unmatched_rows.length}
        >
          {(visible) => <UnmatchedRows entries={shown.unmatched_rows.slice(0, visible)} />}
        </LimitedSection>
      )}
      {shown.unmatched_items.length > 0 && (
        <LimitedSection
          title={t("store.unmatchedItems", { count: count(shown.unmatched_items.length) })}
          lede={t("store.unmatchedItems.lede")}
          count={shown.unmatched_items.length}
        >
          {(visible) => <UnmatchedItems entries={shown.unmatched_items.slice(0, visible)} />}
        </LimitedSection>
      )}
    </div>
  );
}
