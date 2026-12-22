import { StrictMode, useEffect, useRef } from "react";
import { createApiClient } from "../../shared/api/client";
import type { SignsEvent } from "../../shared/api/types";
import { I18nProvider } from "../../shared/i18n";
import { PriceSignsContainer } from "./PriceSignsContainer";

const api = createApiClient();

/** Fire-and-forget: a failed count never reaches the visitor. */
const count = (event: SignsEvent) => void api.recordEvent(event, null).catch(() => undefined);

/** The sign maker of `pages/carteles.astro`. The list stays in the browser; only anonymous counts are sent. */
export function PriceSignsIsland() {
  const visitSent = useRef(false);
  useEffect(() => {
    if (visitSent.current) return;
    visitSent.current = true;
    count("signs_visit");
  }, []);

  return (
    <StrictMode>
      <I18nProvider>
        <PriceSignsContainer onEvent={count} />
      </I18nProvider>
    </StrictMode>
  );
}
