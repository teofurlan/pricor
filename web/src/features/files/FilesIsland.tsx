import { StrictMode } from "react";
import { I18nProvider } from "../../shared/i18n";
import { FilesContainer } from "./FilesContainer";

/** The formats and limits block of `pages/archivos.astro`, filled in from `GET /config` in the browser. */
export function FilesIsland() {
  return (
    <StrictMode>
      <I18nProvider>
        <FilesContainer />
      </I18nProvider>
    </StrictMode>
  );
}
