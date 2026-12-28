import { StrictMode } from "react";
import { I18nProvider } from "../../shared/i18n";
import { AdminContainer } from "./AdminContainer";

/** The usage totals of `pages/admin.astro`. The API decides who may see them. */
export function AdminIsland() {
  return (
    <StrictMode>
      <I18nProvider>
        <AdminContainer />
      </I18nProvider>
    </StrictMode>
  );
}
