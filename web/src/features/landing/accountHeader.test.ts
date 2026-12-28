import { describe, expect, it, vi } from "vitest";
import { initAccountHeader } from "./accountHeader";

function header() {
  const root = document.createElement("header");
  root.innerHTML = `
    <a data-signed-out>Sign in</a>
    <div data-signed-in data-msg-error="Failed" data-msg-busy="Signing out" hidden>
      <span data-email></span><button data-sign-out>Sign out</button><span data-error></span>
    </div>`;
  const get = (name: string) => root.querySelector<HTMLElement>(`[data-${name}]`)!;
  return { root, get };
}

const signedIn = { link: "x", account: { email: "ana@example.com" } };

describe("landing account header", () => {
  it("keeps sign in for a visitor without an account", async () => {
    const { root, get } = header();
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(null), signOut: vi.fn() }, root);
    expect(get("signed-out").hidden).toBe(false);
    expect(get("signed-in").hidden).toBe(true);
  });

  it("shows the account and returns to sign in after signing out", async () => {
    const { root, get } = header();
    const signOut = vi.fn().mockResolvedValue({ status: "signed_out" });
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(signedIn), signOut }, root);
    expect(get("email").textContent).toBe("ana@example.com");
    expect(get("signed-out").hidden).toBe(true);

    get("sign-out").click();

    await vi.waitFor(() => expect(get("signed-out").hidden).toBe(false));
    expect(signOut).toHaveBeenCalledTimes(1);
    expect(get("signed-in").hidden).toBe(true);
  });

  it("says so when signing out fails", async () => {
    const { root, get } = header();
    const signOut = vi.fn().mockRejectedValue(new Error("offline"));
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(signedIn), signOut }, root);

    get("sign-out").click();

    await vi.waitFor(() => expect(get("error").textContent).toBe("Failed"));
    expect(get("signed-in").hidden).toBe(false);
  });
});
