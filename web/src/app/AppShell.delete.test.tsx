import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type WorkspaceApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import type { WorkspaceInfo } from "../shared/api/types";
import { leaveToLanding } from "../shared/lib/leaveToLanding";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

vi.mock("../shared/lib/leaveToLanding", () => ({ leaveToLanding: vi.fn() }));

const TOKEN = "a".repeat(43);
const ANONYMOUS: WorkspaceInfo = { link: `https://pricor.test/app#w=${TOKEN}` };
const withMethods = (...sign_in_methods: ("password" | "google")[]): WorkspaceInfo => ({
  ...ANONYMOUS, account: { email: "ana@example.com", sign_in_methods },
});
const refusal = (status: number, code: string) => new ApiError(status, code, code);

function mount(info: WorkspaceInfo, overrides: Partial<WorkspaceApiClient> = {}) {
  const deleteWorkspace = vi.fn().mockResolvedValue({ status: "deleted" });
  const client = {
    listSheets: vi.fn().mockResolvedValue([]),
    config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true, workspaces: true, google_client_id: "client-123" }),
    workspace: vi.fn().mockResolvedValue(info),
    currentWorkspace: vi.fn().mockResolvedValue(info),
    signOut: vi.fn(),
    deleteWorkspace,
    ...overrides,
  } as unknown as ApiClient & WorkspaceApiClient;
  renderWithI18n(<ServerConfigProvider api={client}><AppShell api={client} /></ServerConfigProvider>, "en");
  return { client, deleteWorkspace: client.deleteWorkspace as typeof deleteWorkspace };
}

async function openSettings() {
  await screen.findByRole("heading", { level: 1 }, { timeout: 5000 });
  await screen.findByText(/^(ana@example\.com|You are not signed in)/, { selector: "main p" });
}

async function open(name: "Delete account" | "Delete my work") {
  await openSettings();
  const opener = screen.getByRole("button", { name });
  await userEvent.click(opener);
  const dialog = await screen.findByRole("alertdialog");
  await waitFor(() => expect(screen.queryByText("Looking up your data…")).not.toBeInTheDocument());
  return { opener, dialog };
}

type GoogleHook = { __pricorGooglePrompt?: (callback: (credential: string) => void) => void };

describe("deleting the workspace from the app", () => {
  beforeEach(() => {
    vi.mocked(leaveToLanding).mockClear();
    window.history.replaceState(null, "", "/app#perfil");
  });
  afterEach(() => { delete (window as unknown as GoogleHook).__pricorGooglePrompt; });

  it("brings the whole question into view once it has loaded", async () => {
    const seen: string[] = [];
    Element.prototype.scrollIntoView = function (this: Element) { seen.push(this.textContent ?? ""); };
    try {
      mount(withMethods("password"));
      await open("Delete account");
      expect(seen.at(-1)).toContain("cannot be undone");
    } finally {
      delete (Element.prototype as Partial<Element>).scrollIntoView;
    }
  });

  it("says what is lost and deletes work without an account", async () => {
    const { deleteWorkspace } = mount(ANONYMOUS);
    const { dialog } = await open("Delete my work");
    expect(dialog).toHaveFocus();
    expect(dialog).toHaveAccessibleName("Delete all your work?");
    expect(dialog).toHaveAccessibleDescription(/price history, suppliers, notes and output format.*cannot be undone/i);
    expect(screen.queryByLabelText("Enter your password to confirm")).not.toBeInTheDocument();
    expect(deleteWorkspace).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Delete everything" }));

    expect(await screen.findByRole("heading", { name: "We deleted your work" })).toHaveFocus();
    expect(deleteWorkspace).toHaveBeenCalledExactlyOnceWith(TOKEN, {});
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Back to the home page" }));
    expect(leaveToLanding).toHaveBeenCalledTimes(1);
  });

  it("asks for the password of an account and names it", async () => {
    const { deleteWorkspace } = mount(withMethods("password"));
    const { dialog } = await open("Delete account");
    expect(dialog).toHaveAccessibleName("Delete the account ana@example.com?");
    expect(screen.queryByRole("button", { name: "Continue with Google" })).not.toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "Delete account and data" });
    expect(submit).toBeDisabled();

    await userEvent.type(screen.getByLabelText("Enter your password to confirm"), "my-password{Enter}");

    expect(await screen.findByRole("heading", { name: "We deleted your account and your data" })).toBeInTheDocument();
    expect(deleteWorkspace).toHaveBeenCalledExactlyOnceWith(TOKEN, { password: "my-password" });
  });

  it("needs a new Google sign-in and then the button for an account without a password", async () => {
    let answer: (credential: string) => void = () => {};
    (window as unknown as GoogleHook).__pricorGooglePrompt = (callback) => { answer = callback; };
    const { deleteWorkspace } = mount(withMethods("google"));
    await open("Delete account");
    expect(screen.queryByLabelText("Enter your password to confirm")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete account and data" })).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    act(() => answer("google-credential"));

    expect(screen.getByText("Google account confirmed.")).toBeInTheDocument();
    expect(deleteWorkspace).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete account and data" }));
    expect(deleteWorkspace).toHaveBeenCalledExactlyOnceWith(TOKEN, { credential: "google-credential" });
  });

  it("asks for Google again when it was another account", async () => {
    (window as unknown as GoogleHook).__pricorGooglePrompt = (callback) => callback("someone-else");
    mount(withMethods("google"), { deleteWorkspace: vi.fn().mockRejectedValue(refusal(403, "google_account_mismatch")) });
    await open("Delete account");
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete account and data" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("not this space's Google account");
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete account and data" })).toBeDisabled();
  });

  it.each([
    [refusal(401, "invalid_credentials"), "not the account's password"],
    [refusal(503, "delete_unavailable"), "Nothing was deleted"],
    [refusal(409, "workspace_changed"), "no longer uses the same space"],
    // The answer was lost: it may or may not have been deleted.
    [refusal(0, "network_error"), "could not confirm that it was deleted"],
    [refusal(500, "internal"), "could not confirm that it was deleted"],
  ])("never reports success on %s", async (failure, text) => {
    mount(withMethods("password"), { deleteWorkspace: vi.fn().mockRejectedValue(failure) });
    await open("Delete account");
    await userEvent.type(screen.getByLabelText("Enter your password to confirm"), "my-password{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.queryByRole("heading", { name: /We deleted/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete account and data" })).toBeEnabled();
  });

  it("retries a deletion that left a copy, and leaves the app if the reader gives up", async () => {
    const deleteWorkspace = vi.fn().mockRejectedValueOnce(refusal(503, "delete_incomplete")).mockRejectedValueOnce(refusal(503, "delete_incomplete")).mockResolvedValue({ status: "deleted" });
    mount(withMethods("password"), { deleteWorkspace });
    await open("Delete account");
    await userEvent.type(screen.getByLabelText("Enter your password to confirm"), "my-password{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent("a copy is still on the server");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(deleteWorkspace).toHaveBeenCalledTimes(2));
    await userEvent.click(await screen.findByRole("button", { name: "Back to the home page" }));
    expect(leaveToLanding).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "We deleted your account and your data" })).toBeInTheDocument();
  });

  it("shows what the browser uses now, not what the page loaded with", async () => {
    // Another tab signs in between the page and the question.
    mount(ANONYMOUS, { currentWorkspace: vi.fn().mockResolvedValueOnce(ANONYMOUS).mockResolvedValue(withMethods("password")) });
    const { dialog } = await open("Delete my work");
    await waitFor(() => expect(dialog).toHaveAccessibleName("Delete the account ana@example.com?"));
    expect(screen.getByRole("button", { name: "Delete account and data" })).toBeDisabled();
  });

  it("does not delete the space another tab opened", async () => {
    // The page shows one space; another tab opened a different personal link in the same browser.
    const other: WorkspaceInfo = { link: `https://pricor.test/app#w=${"b".repeat(43)}` };
    const { deleteWorkspace } = mount(ANONYMOUS, { currentWorkspace: vi.fn().mockResolvedValueOnce(ANONYMOUS).mockResolvedValue(other) });
    await open("Delete my work");
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer uses the same space");
    expect(screen.queryByRole("button", { name: "Delete everything" })).not.toBeInTheDocument();
    expect(deleteWorkspace).not.toHaveBeenCalled();
  });

  it("does not ask for a password it cannot use", async () => {
    const other = { ...withMethods("password"), link: `https://pricor.test/app#w=${"b".repeat(43)}` };
    const shown = withMethods("password");
    mount(shown, { currentWorkspace: vi.fn().mockResolvedValueOnce(shown).mockResolvedValue(other) });
    await open("Delete account");
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer uses the same space");
    expect(screen.queryByLabelText("Enter your password to confirm")).not.toBeInTheDocument();
  });

  it("does not show the account of a space another tab opened as if it were this one's", async () => {
    const other = { ...withMethods("password"), link: `https://pricor.test/app#w=${"b".repeat(43)}` };
    const { client } = mount(ANONYMOUS, { currentWorkspace: vi.fn().mockResolvedValue(other) });
    await openSettings();
    await waitFor(() => expect(client.currentWorkspace).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryByText("ana@example.com")).not.toBeInTheDocument();
  });

  it("offers nothing to delete when the workspace cannot be read", async () => {
    mount(ANONYMOUS, { currentWorkspace: vi.fn().mockRejectedValue(new Error("offline")) });
    await open("Delete my work");
    expect(await screen.findByRole("alert")).toHaveTextContent("nothing was deleted");
    expect(screen.queryByRole("button", { name: "Delete everything" })).not.toBeInTheDocument();
  });

  it.each(["Cancel", "Escape"])("closes with %s and gives the focus back", async (way) => {
    const { deleteWorkspace } = mount(ANONYMOUS);
    const { opener } = await open("Delete my work");
    if (way === "Escape") await userEvent.keyboard("{Escape}");
    else await userEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
    expect(deleteWorkspace).not.toHaveBeenCalled();
  });

  it("offers no deletion when the server has none", async () => {
    mount(ANONYMOUS, { deleteWorkspace: undefined });
    await openSettings();
    expect(screen.queryByRole("button", { name: "Delete my work" })).not.toBeInTheDocument();
  });
});
