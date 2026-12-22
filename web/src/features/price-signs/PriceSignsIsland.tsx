import { StrictMode } from "react";
import { I18nProvider } from "../../shared/i18n";
import { PriceSignsContainer } from "./PriceSignsContainer";

/** The sign maker of `pages/carteles.astro`. Everything it does happens in the browser. */
export function PriceSignsIsland() {
  return (
    <StrictMode>
      <I18nProvider>
        <PriceSignsContainer />
      </I18nProvider>
    </StrictMode>
  );
}
