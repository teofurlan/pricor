import { createApiClient, type ApiClient, type WorkspaceApiClient } from "../../shared/api/client";

type AccountApi = Pick<WorkspaceApiClient, "currentWorkspace" | "signOut">;

/** Swaps "sign in" for the account and its sign-out when the browser already has a session. */
export async function initAccountHeader(
  api: AccountApi = createApiClient() as ApiClient & WorkspaceApiClient,
  scope: ParentNode = document,
): Promise<void> {
  const signedOut = scope.querySelector<HTMLElement>("[data-signed-out]");
  const signedIn = scope.querySelector<HTMLElement>("[data-signed-in]");
  const email = signedIn?.querySelector<HTMLElement>("[data-email]");
  const button = signedIn?.querySelector<HTMLButtonElement>("[data-sign-out]");
  const error = signedIn?.querySelector<HTMLElement>("[data-error]");
  if (!signedOut || !signedIn || !email || !button || !error) return;

  // currentWorkspace never creates a workspace; a visitor without one keeps "sign in".
  const current = await api.currentWorkspace().catch(() => null);
  const address = current?.account?.email;
  if (!address || !api.signOut) return;

  email.textContent = address;
  email.title = address;
  signedOut.hidden = true;
  signedIn.hidden = false;

  const label = button.textContent ?? "";
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.textContent = signedIn.dataset.msgBusy ?? label;
    error.textContent = "";
    try {
      await api.signOut!();
      signedIn.hidden = true;
      signedOut.hidden = false;
    } catch {
      error.textContent = signedIn.dataset.msgError ?? "";
    } finally {
      button.disabled = false;
      button.textContent = label;
    }
  });
}
