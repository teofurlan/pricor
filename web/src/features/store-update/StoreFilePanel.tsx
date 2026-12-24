import { useId, useState } from "react";
import type { StoreReview } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeError } from "../../shared/i18n/serverText";
import { formatInteger } from "../../shared/lib/decimalText";
import { toApiError } from "../../shared/lib/usePreview";
import { Button } from "../../shared/ui/atoms/Button";
import { approvedPrices, isChange, needsReview, type Choices } from "./storeReview";

interface Props {
  review: StoreReview;
  choices: Choices;
  /** Gets the file with these prices, by row of the store's file; rejects when there is none. */
  onDownload(prices: Record<number, string>): Promise<void>;
}

/** What the file for the store will carry, how to get it, and how to import it. */
export function StoreFilePanel({ review, choices, onDownload }: Props) {
  const { t, language } = useI18n();
  const headingId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const changes = review.matched.filter(isChange);
  const prices = approvedPrices(review, choices);
  const included = Object.keys(prices).length;
  const waiting = changes.filter((pair) => needsReview(pair) && !(pair.item.row_number in prices)).length;
  const count = (value: number) => formatInteger(value, language);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      await onDownload(prices);
    } catch (failure) {
      setError(describeError(toApiError(failure), language));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="store-update" aria-labelledby={headingId}>
      <h3 id={headingId} className="subtitle">{t("store.update.title")}</h3>
      <div role="status">
        <p className="store-update__count">{t("store.update.count", { count: count(included), total: count(changes.length) })}</p>
        {waiting > 0 && <p>{t("store.update.waiting", { count: count(waiting) })}</p>}
      </div>
      <div className="actions">
        <Button variant="primary" disabled={included === 0} loading={busy} onClick={() => void download()}>{t("store.update.download")}</Button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      <ul className="store-update__steps">
        <li>{t("store.update.how.existing")}</li>
        <li>{t("store.update.how.stock")}</li>
        <li>{t("store.update.how.excel")}</li>
      </ul>
    </section>
  );
}
