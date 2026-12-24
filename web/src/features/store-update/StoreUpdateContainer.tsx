import { useEffect, useRef, useState } from "react";
import type { ApiError, StoreUpdateApiClient, SupplierMarkupApiClient } from "../../shared/api/client";
import type { StoreItem, StoreReview } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeError } from "../../shared/i18n/serverText";
import { saveBlob } from "../../shared/lib/saveBlob";
import { toApiError } from "../../shared/lib/usePreview";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { SupplierMarkupContainer } from "../export";
import { StoreFileSlot } from "./StoreFileSlot";
import { StoreReviewView } from "./StoreReviewView";

interface Props {
  api: StoreUpdateApiClient;
  /** Absent when the server keeps no markup per supplier. */
  markupApi: SupplierMarkupApiClient | null;
  sessionId: string;
  supplier: string;
  /** The store's file, held by the caller so that leaving this screen does not lose it. */
  file: File | null;
  onFile: (file: File) => void;
  /** Opens the view with the store-wide markup, VAT and rounding; absent without an output format. */
  onOpenFormat?: () => void;
}

const ignoreEditing = () => undefined;

/**
 * What a signed list would change in the shop's Tiendanube store. The store's file stays in this
 * page: it is sent with every comparison and the server does not keep it.
 */
export function StoreUpdateContainer({ api, markupApi, sessionId, supplier, file, onFile, onOpenFormat }: Props) {
  const { t, language } = useI18n();
  const [review, setReview] = useState<StoreReview | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  async function compare(next: File) {
    const request = ++latest.current;
    if (next !== file) setReview(null);
    if (next !== file) onFile(next);
    setBusy(true);
    setError(null);
    try {
      const result = await api.matchStore(sessionId, next);
      if (request === latest.current) setReview(result);
    } catch (failure) {
      if (request !== latest.current) return;
      setReview(null);
      setError(toApiError(failure));
    } finally {
      if (request === latest.current) setBusy(false);
    }
  }

  // Coming back with a file already chosen: the pricing may have changed meanwhile, so compare again.
  useEffect(() => { if (file) void compare(file); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function link(code: string, items: StoreItem[]) {
    if (!file) return;
    await api.linkStoreItems(sessionId, code, items);
    await compare(file);
  }

  async function download(prices: Record<number, string>) {
    if (!file) return;
    const update = await api.updateStore(sessionId, file, prices);
    saveBlob(update.blob, update.fileName);
  }

  const again = () => { if (file) void compare(file); };
  const pricing = review?.pricing;

  return (
    <div className="stack">
      <StoreFileSlot file={file} busy={busy} onFile={(next) => void compare(next)} />
      {busy && !review && <TapeLoader text={t("store.loading")} />}
      {error && <p role="alert" className="error">{describeError(error, language)}</p>}
      {review && pricing && (
        <StoreReviewView
          review={review}
          onLink={link}
          onDownload={download}
          pricingControls={!pricing.frozen && (
            <>
              {markupApi && (
                <SupplierMarkupContainer
                  api={markupApi}
                  supplier={supplier}
                  storeMarkup={pricing.markup_from === "store" ? pricing.markup_percent : null}
                  hint={t("store.markup.hint")}
                  onEditing={ignoreEditing}
                  onSaved={again}
                />
              )}
              {onOpenFormat && <Button variant="link" onClick={onOpenFormat}>{t("store.openFormat")}</Button>}
            </>
          )}
          actions={<Button disabled={busy} loading={busy} onClick={again}>{t("store.again")}</Button>}
        />
      )}
    </div>
  );
}
