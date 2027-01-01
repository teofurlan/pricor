import { Fragment, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import type { Language, StoreItem, StoreMatchedPair, StorePricing, StoreReview, StoreUnmatchedItem, StoreUnmatchedRow } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { useCsvDelimiter } from "../../shared/lib/csvDelimiter";
import { csvBlob, csvDecimal } from "../../shared/lib/csvText";
import { formatFigure, formatInteger } from "../../shared/lib/decimalText";
import { foldText } from "../../shared/lib/foldText";
import { signedPercent } from "../../shared/lib/percent";
import { saveBlob } from "../../shared/lib/saveBlob";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeFigure } from "../../shared/ui/atoms/TapeFigure";
import { LimitedSection } from "../../shared/ui/molecules/LimitedSection";
import { LinkEditor } from "./LinkEditor";
import { StoreFilePanel } from "./StoreFilePanel";
import { choose, filterReview, isChange, isIncluded, isLinked, itemName, linkTarget, missingLinks, needsReview, repeatedCodes, storeCatalog, variantText, type Choices, type LinkTarget } from "./storeReview";

interface Props {
  review: StoreReview;
  /** Remembers which products a code goes with and compares again; rejects when it was not saved. */
  onLink(code: string, items: StoreItem[]): Promise<void>;
  /** Gets the file for the store with these prices, by row of its file; rejects when there is none. */
  onDownload(prices: Record<number, string>): Promise<void>;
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

/** The link being edited, and how a table opens it. A pair can be in two tables, so the place counts. */
interface Linking {
  openAt: string | null;
  editor(target: LinkTarget): ReactNode;
  open(place: string): void;
}

/** Which new prices go in the store's file, and how a table changes it. */
interface Including {
  includes(pair: StoreMatchedPair): boolean;
  include(pairs: StoreMatchedPair[], included: boolean): void;
}

const openerId = (place: string) => `store-link-${place}`;

function LinkButton({ place, code, linking, children }: { place: string; code: string; linking: Linking; children: ReactNode }) {
  return (
    <Button id={openerId(place)} variant="link" className="store-link__open" aria-expanded={linking.openAt === place} onClick={() => linking.open(place)}>
      {children} <span className="sr-only">{code}</span>
    </Button>
  );
}

function Notes({ pair, missing }: { pair: StoreMatchedPair; missing: string[] }) {
  const { t, language } = useI18n();
  const promotional = money(pair.item.promotional_price, language);
  const alerts: string[] = [];
  if (pair.large_change) alerts.push(t("store.note.large"));
  if (pair.barcode_differs) alerts.push(t("store.note.barcode"));
  if (pair.promotion === "below_cost") alerts.push(t("store.note.promotion.belowCost", { price: promotional, cost: money(pair.cost, language) }));
  if (pair.promotion === "not_below_price") alerts.push(t("store.note.promotion.notBelowPrice", { price: promotional }));
  if (missing.length > 0) alerts.push(t("store.note.linkMissing", { missing: missing.join(", ") }));
  const quiet: string[] = [];
  if (isLinked(pair)) quiet.push(t("store.note.linked"));
  if (pair.no_price_reason) quiet.push(t(`store.noPrice.${pair.no_price_reason}`, { currency: pair.row.currency }));
  if (pair.promotion === "active") quiet.push(t("store.note.promotion.active", { price: promotional }));
  return (
    <>
      {alerts.map((text) => <span key={text} className="store-note store-note--alert">{text}</span>)}
      {quiet.map((text) => <span key={text} className="store-note">{text}</span>)}
    </>
  );
}

function PairTable({ section, pairs, review, linking, including }: { section: string; pairs: StoreMatchedPair[]; review: StoreReview; linking: Linking; including: Including }) {
  const { t, language } = useI18n();
  const choosable = pairs.some(isChange);
  return (
    <table className="table table--report table--store">
      <thead>
        <tr>
          {choosable && <th scope="col" className="col--include">{t("store.col.include")}</th>}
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
          const place = `${section}-${pair.item.row_number}`;
          const linked = isLinked(pair);
          return (
            <Fragment key={pair.item.row_number}>
              <tr className={needsReview(pair) ? "row--anomaly" : undefined}>
                {choosable && (
                  <td>
                    {isChange(pair) && (
                      <label className="store-include">
                        <input type="checkbox" checked={including.includes(pair)} onChange={(event) => including.include([pair], event.target.checked)} />
                        <span className="store-include__label">{t("store.include")}</span> <span className="sr-only">{`${pair.row.supplier_code} ${itemName(pair.item)}`}</span>
                      </label>
                    )}
                  </td>
                )}
                <th scope="row">{pair.row.supplier_code}</th>
                <td>
                  <span className="store-product">{pair.item.name}</span>
                  {variant && <span className="store-product__variant">{variant}</span>}
                  <span className="store-product__list">{t("store.inList", { name: pair.row.description })}</span>
                </td>
                <td className="num" data-label={t("store.col.today")}>{money(pair.item.price, language)}</td>
                <td className={`num${direction}`} data-label={t("store.col.new")}>{money(pair.new_price, language)}</td>
                <td className={`num${direction}`} data-label={t("report.col.percent")}>{pair.change_pct === null ? "" : formatFigure(signedPercent(pair.change_pct), language)}</td>
                <td>
                  <Notes pair={pair} missing={linked ? missingLinks(review, pair.row.supplier_code) : []} />
                  {linked && <LinkButton place={place} code={pair.row.supplier_code} linking={linking}>{t("store.link.change")}</LinkButton>}
                </td>
              </tr>
              {linking.openAt === place && <tr className="store-link__row"><td colSpan={choosable ? 7 : 6}>{linking.editor(linkTarget(review, pair.row))}</td></tr>}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

function unmatchedReason(t: ReturnType<typeof useI18n>["t"], review: StoreReview, { row, reason, candidates }: StoreUnmatchedRow): string {
  return t(`store.row.${reason}`, { names: candidates.map(itemName).join(", "), missing: missingLinks(review, row.supplier_code).join(", ") });
}

function UnmatchedRows({ entries, review, linking }: { entries: StoreUnmatchedRow[]; review: StoreReview; linking: Linking }) {
  const { t } = useI18n();
  const repeated = useMemo(() => repeatedCodes(review), [review]);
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
        {entries.map((entry) => {
          const { row } = entry;
          const place = `row-${row.row_number}`;
          return (
            <Fragment key={row.row_number}>
              <tr>
                <th scope="row">{row.supplier_code}</th>
                <td>{row.description}</td>
                <td>
                  <span className="store-reason">{unmatchedReason(t, review, entry)}</span>
                  {repeated(row.supplier_code)
                    ? <span className="store-note">{t("store.link.repeated")}</span>
                    : <LinkButton place={place} code={row.supplier_code} linking={linking}>{t("store.link.open")}</LinkButton>}
                </td>
              </tr>
              {linking.openAt === place && <tr className="store-link__row"><td colSpan={3}>{linking.editor(linkTarget(review, row, entry.candidates))}</td></tr>}
            </Fragment>
          );
        })}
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

/** "Ferretería Norte" -> "ferreteria-norte", as the server names its downloads. */
const fileSlug = (name: string) => foldText(name).replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "supplier";

const STATUS_SECTIONS = ["up", "down", "new", "no_price", "same"] as const;

/** What the signed list would change in the store: a summary, what needs a look, then every group. */
export function StoreReviewView({ review, onLink, onDownload, pricingControls, actions }: Props) {
  const { t, language } = useI18n();
  const [query, setQuery] = useState("");
  const searchId = useId();
  const shown = useMemo(() => filterReview(review, query), [review, query]);
  const catalog = useMemo(() => storeCatalog(review), [review]);
  const [openAt, setOpenAt] = useState<string | null>(null);
  const [linkResult, setLinkResult] = useState("");
  const [choices, setChoices] = useState<Choices>(() => new Map());
  const [delimiter] = useCsvDelimiter();
  const resultRef = useRef<HTMLParagraphElement>(null);
  // The row that was linked moves to another group: keep the keyboard here, without scrolling away.
  useEffect(() => { if (linkResult) resultRef.current?.focus({ preventScroll: true }); }, [linkResult]);
  const { summary, pricing } = review;
  const toReview = shown.matched.filter(needsReview);
  const empty = shown.matched.length + shown.unmatched_rows.length + shown.unmatched_items.length === 0;
  const count = (value: number) => formatInteger(value, language);

  /** Every row without a match, whatever is typed in the search. */
  function downloadUnmatched() {
    const header = (["row", "code", "barcode", "description", "cost", "currency", "reason"] as const).map((name) => t(`store.unmatched.${name}`));
    const rows = review.unmatched_rows.map((entry) => [
      String(entry.row.row_number), entry.row.supplier_code, entry.row.barcode ?? "", entry.row.description,
      csvDecimal(entry.row.unit_cost_net, delimiter), entry.row.currency, unmatchedReason(t, review, entry),
    ]);
    saveBlob(csvBlob([header, ...rows], delimiter), `pricor-${fileSlug(review.supplier_name)}-${review.import_id.slice(0, 8)}-unmatched.csv`);
  }

  const including: Including = {
    includes: (pair) => isIncluded(pair, choices),
    include: (pairs, included) => setChoices((current) => choose(current, pairs, included)),
  };
  const toChoose = toReview.filter(isChange);

  const linking: Linking = {
    openAt,
    open: (place) => {
      setLinkResult("");
      setOpenAt((current) => (current === place ? null : place));
    },
    editor: (target) => (
      <LinkEditor
        key={openAt}
        target={target}
        catalog={catalog}
        onCancel={() => {
          if (openAt) document.getElementById(openerId(openAt))?.focus();
          setOpenAt(null);
        }}
        onSave={async (items) => {
          await onLink(target.code, items);
          setOpenAt(null);
          setLinkResult(t(items.length ? "store.link.saved" : "store.link.removed", { code: target.code }));
        }}
      />
    ),
  };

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

      {review.matched.some(isChange) && <StoreFilePanel review={review} choices={choices} onDownload={onDownload} />}
      {empty && query.trim() !== "" && <p className="empty-state">{t("store.search.empty", { query: query.trim() })}</p>}
      {toReview.length > 0 && (
        <LimitedSection
          title={t("store.review", { count: count(toReview.length) })}
          lede={t("store.review.lede")}
          count={toReview.length}
          tools={toChoose.length > 0 && (
            <>
              <Button disabled={toChoose.every(including.includes)} onClick={() => including.include(toChoose, true)}>{t("store.include.all")}</Button>
              <Button disabled={!toChoose.some(including.includes)} onClick={() => including.include(toChoose, false)}>{t("store.include.none")}</Button>
            </>
          )}
        >
          {(visible) => <PairTable section="review" pairs={toReview.slice(0, visible)} review={review} linking={linking} including={including} />}
        </LimitedSection>
      )}
      {STATUS_SECTIONS.map((status) => {
        const pairs = shown.matched.filter((pair) => pair.status === status);
        return pairs.length > 0 && (
          <LimitedSection key={status} title={t(`store.status.${status}`, { count: count(pairs.length) })} count={pairs.length}>
            {(visible) => <PairTable section={status} pairs={pairs.slice(0, visible)} review={review} linking={linking} including={including} />}
          </LimitedSection>
        );
      })}
      <p ref={resultRef} role="status" tabIndex={-1} className="store-link__result">{linkResult}</p>
      {shown.unmatched_rows.length > 0 && (
        <LimitedSection
          title={t("store.unmatchedRows", { count: count(shown.unmatched_rows.length) })}
          lede={t("store.unmatchedRows.lede")}
          count={shown.unmatched_rows.length}
          tools={<Button onClick={downloadUnmatched}>{t("store.unmatched.download")}</Button>}
        >
          {(visible) => <UnmatchedRows entries={shown.unmatched_rows.slice(0, visible)} review={review} linking={linking} />}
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
