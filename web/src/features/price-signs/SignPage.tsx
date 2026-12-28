import type { CSSProperties } from "react";
import { useI18n } from "../../shared/i18n";
import { inkOn, type Design } from "./design";
import { formatPrice, type Product } from "./table";

/** One A4 sheet. Every size inside is relative to the sheet, so the preview and the print match. */
export function SignPage({ products, design }: { products: readonly Product[]; design: Design }) {
  const { columns, rows } = design.layout;
  const custom = design.color.startsWith("#") ? (design.color as `#${string}`) : null;
  const inks = custom ? ({ "--sign-ink": custom, "--band-ink": inkOn(custom) } as CSSProperties) : undefined;
  return (
    <div className="sheet-a4" style={inks} data-color={design.color} data-layout={design.layout.id}>
      <div className="sheet-a4__grid" style={{ "--columns": columns, "--rows": rows } as CSSProperties}>
        {products.map((product) => (
          <Sign key={product.id} product={product} band={design.band.trim()} />
        ))}
      </div>
    </div>
  );
}

function Sign({ product, band }: { product: Product; band: string }) {
  const { t } = useI18n();
  const price = formatPrice(product.price);
  const { oldPrice } = product;
  // An "old" price that is not higher would advertise a discount that does not exist.
  const before = oldPrice?.currency === product.price.currency && oldPrice.amount > product.price.amount ? oldPrice : null;
  const size = { "--name-length": Math.max(product.name.length, 12), "--price-length": price.length } as CSSProperties;
  return (
    <article className="sign" style={size}>
      {band && <p className="sign__band">{band}</p>}
      <div className="sign__body">
        <p className="sign__name">{product.name}</p>
        {before && (
          <p className="sign__before">
            {t("signs.before")} <s>{formatPrice(before)}</s>
          </p>
        )}
        <p className="sign__price">{price}</p>
        {product.code && <p className="sign__code">{product.code}</p>}
      </div>
    </article>
  );
}
