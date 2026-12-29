import { createApiClient, type ApiClient, type WorkspaceApiClient } from "../../shared/api/client";
import { onDismiss } from "../../shared/lib/dismiss";

type AccountApi = Pick<WorkspaceApiClient, "currentWorkspace" | "signOut">;

/** Swaps "sign in" for the account menu when the browser already has a session. */
export async function initAccountHeader(
  api: AccountApi = createApiClient() as ApiClient & WorkspaceApiClient,
  scope: ParentNode = document,
): Promise<void> {
  const signedOut = scope.querySelector<HTMLElement>("[data-signed-out]");
  const signedIn = scope.querySelector<HTMLElement>("[data-signed-in]");
  const key = signedIn?.querySelector<HTMLButtonElement>("[data-menu-key]");
  const menu = signedIn?.querySelector<HTMLElement>("[data-menu]");
  const initial = signedIn?.querySelector<HTMLElement>("[data-initial]");
  const email = signedIn?.querySelector<HTMLElement>("[data-email]");
  const button = signedIn?.querySelector<HTMLButtonElement>("[data-sign-out]");
  const error = signedIn?.querySelector<HTMLElement>("[data-error]");
  if (!signedOut || !signedIn || !key || !menu || !initial || !email || !button || !error) return;

  // currentWorkspace never creates a workspace; a visitor without one keeps "sign in".
  const current = await api.currentWorkspace().catch(() => null);
  const address = current?.account?.email;
  if (!address || !api.signOut) return;

  email.textContent = address;
  initial.textContent = address.charAt(0).toUpperCase();
  signedOut.hidden = true;
  signedIn.hidden = false;

  let stopWatching: (() => void) | null = null;
  const show = (open: boolean) => {
    menu.hidden = !open;
    key.setAttribute("aria-expanded", String(open));
    stopWatching?.();
    stopWatching = open ? onDismiss(signedIn, (byKey) => { show(false); if (byKey) key.focus(); }) : null;
  };
  key.addEventListener("click", () => { error.textContent = ""; show(menu.hidden); });

  const label = button.textContent ?? "";
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.textContent = signedIn.dataset.msgBusy ?? label;
    error.textContent = "";
    try {
      await api.signOut!();
      show(false);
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
