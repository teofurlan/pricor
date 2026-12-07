import { StrictMode } from "react";
import { I18nProvider } from "../../shared/i18n";
import { AuthContainer } from "./AuthContainer";

/** Sign-in and account creation flow mounted by `pages/ingresar.astro` as a client-only island. */
export function AuthIsland() {
  return (
    <StrictMode>
      <I18nProvider>
        <AuthContainer />
      </I18nProvider>
    </StrictMode>
  );
}
