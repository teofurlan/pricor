import { describe, expect, it, vi } from "vitest";
import { initAccountHeader } from "./accountHeader";

function header() {
  const root = document.createElement("header");
  root.innerHTML = `
    <a data-signed-out>Sign in</a>
    <div data-signed-in data-msg-error="Failed" data-msg-busy="Signing out" hidden>
      <button data-menu-key aria-expanded="false"><span data-initial></span></button>
      <div data-menu hidden>
        <p data-email></p><a href="/app">Go to the app</a><button data-sign-out>Sign out</button><span data-error></span>
      </div>
    </div>`;
  document.body.replaceChildren(root);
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

  it("shows the initial and keeps the email and the way out inside the menu", async () => {
    const { root, get } = header();
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(signedIn), signOut: vi.fn() }, root);
    expect(get("signed-out").hidden).toBe(true);
    expect(get("initial").textContent).toBe("A");
    expect(get("email").textContent).toBe("ana@example.com");
    expect(get("menu").hidden).toBe(true);

    get("menu-key").click();
    expect(get("menu").hidden).toBe(false);
    expect(get("menu-key").getAttribute("aria-expanded")).toBe("true");

    get("menu-key").click();
    expect(get("menu").hidden).toBe(true);
    expect(get("menu-key").getAttribute("aria-expanded")).toBe("false");
  });

  it("closes the menu with Escape, giving the focus back, and with a press elsewhere", async () => {
    const { root, get } = header();
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(signedIn), signOut: vi.fn() }, root);

    get("menu-key").click();
    get("sign-out").focus();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(get("menu").hidden).toBe(true);
    expect(document.activeElement).toBe(get("menu-key"));

    get("menu-key").click();
    document.body.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    expect(get("menu").hidden).toBe(true);
  });

  it("returns to sign in after signing out", async () => {
    const { root, get } = header();
    const signOut = vi.fn().mockResolvedValue({ status: "signed_out" });
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(signedIn), signOut }, root);

    get("menu-key").click();
    get("sign-out").click();

    await vi.waitFor(() => expect(get("signed-out").hidden).toBe(false));
    expect(signOut).toHaveBeenCalledTimes(1);
    expect(get("signed-in").hidden).toBe(true);
  });

  it("says so when signing out fails", async () => {
    const { root, get } = header();
    const signOut = vi.fn().mockRejectedValue(new Error("offline"));
    await initAccountHeader({ currentWorkspace: vi.fn().mockResolvedValue(signedIn), signOut }, root);

    get("menu-key").click();
    get("sign-out").click();

    await vi.waitFor(() => expect(get("error").textContent).toBe("Failed"));
    expect(get("signed-in").hidden).toBe(false);
    expect(get("menu").hidden).toBe(false);
  });
});
