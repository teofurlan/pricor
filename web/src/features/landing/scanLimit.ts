import { createApiClient, type ApiClient } from "../../shared/api/client";

/**
 * Puts the server's page limit for scanned PDFs in the composer, as the supported files page does, so the number is never
 * repeated by hand. Without an answer the text already on the page stays: it says there is a limit, with no figure.
 */
export async function showScanLimit(target: HTMLElement, api: Pick<ApiClient, "config"> = createApiClient()): Promise<void> {
  const config = await api.config().catch(() => null);
  const pages = config?.upload_limits?.max_vision_pages;
  if (pages === undefined) return;
  target.textContent = (target.dataset.msgLimit ?? "").replace("{pages}", new Intl.NumberFormat("es-AR").format(pages));
}
