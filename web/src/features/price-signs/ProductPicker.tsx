import { useDeferredValue, useId, useMemo, useState } from "react";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { formatPrice, type Extraction, type Product } from "./table";

const VISIBLE = 100;
const searchable = (text: string) => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

interface Props {
  extraction: Extraction;
  selected: ReadonlySet<number>;
  onSelect(ids: ReadonlySet<number>): void;
}

export function ProductPicker({ extraction: { products, skipped }, selected, onSelect }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const [query, setQuery] = useState("");
  const search = useDeferredValue(query);
  const index = useMemo(() => products.map((product) => searchable(`${product.name} ${product.code}`)), [products]);
  const matches = useMemo(() => {
    const words = searchable(search).split(/\s+/).filter(Boolean);
    return products.filter((_, i) => words.every((word) => index[i].includes(word)));
  }, [products, index, search]);
  const n = (value: number) => formatInteger(value, language);

  const toggle = ({ id: product }: Product) => {
    const next = new Set(selected);
    if (!next.delete(product)) next.add(product);
    onSelect(next);
  };

  return (
    <div className="signs-products">
      <label className="signs-label" htmlFor={`${id}-search`}>{t("signs.products.search")}</label>
      <input id={`${id}-search`} type="search" className="signs-control" value={query} onChange={(event) => setQuery(event.target.value)} />
      <div className="signs-actions">
        <p className="signs-count" role="status">
          {t("signs.products.count", { selected: n(selected.size), total: n(products.length) })}
        </p>
        <button
          type="button"
          className="signs-link"
          disabled={matches.length === 0}
          onClick={() => onSelect(new Set([...selected, ...matches.map((product) => product.id)]))}
        >
          {t("signs.products.selectAll", { n: n(matches.length) })}
        </button>
        <button type="button" className="signs-link" disabled={selected.size === 0} onClick={() => onSelect(new Set())}>
          {t("signs.products.clear")}
        </button>
      </div>
      {matches.length === 0 ? (
        <p className="signs-hint">{t(products.length ? "signs.products.noMatch" : "signs.products.none")}</p>
      ) : (
        <ul className="signs-list" tabIndex={0} aria-label={t("signs.products.title")}>
          {matches.slice(0, VISIBLE).map((product) => (
            <li key={product.id}>
              <label className="signs-row">
                <input type="checkbox" checked={selected.has(product.id)} onChange={() => toggle(product)} />
                <span className="signs-row__name">{product.name}</span>
                <span className="signs-row__price">{formatPrice(product.price)}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {matches.length > VISIBLE && <p className="signs-hint">{t("signs.products.more", { n: n(VISIBLE), total: n(matches.length) })}</p>}
      {skipped.length > 0 && (
        <details className="signs-skipped">
          <summary>{t("signs.products.skipped", { n: n(skipped.length) })}</summary>
          <ul>
            {skipped.slice(0, VISIBLE).map((row, i) => <li key={i}>{row}</li>)}
          </ul>
          {skipped.length > VISIBLE && <p className="signs-hint">{t("signs.products.more", { n: n(VISIBLE), total: n(skipped.length) })}</p>}
        </details>
      )}
    </div>
  );
}
