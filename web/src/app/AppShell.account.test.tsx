import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient, type PreferencesApiClient, type WorkspaceApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import type { WorkspaceAccount } from "../shared/api/types";
import { getStoredCsvDelimiter } from "../shared/lib/csvDelimiter";
import { leaveToLanding } from "../shared/lib/leaveToLanding";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

vi.mock("../shared/lib/leaveToLanding", () => ({ leaveToLanding: vi.fn() }));

const LINK = "https://pricor.test/#w=AbCdEf";
const ANA: WorkspaceAccount = { email: "ana@example.com", sign_in_methods: ["password", "google"] };

function mount(account: WorkspaceAccount | null, extra: Partial<WorkspaceApiClient & PreferencesApiClient> = {}) {
  const client = {
    listSheets: vi.fn().mockResolvedValue([]),
    config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true, workspaces: true, google_client_id: "client-123" }),
    workspace: vi.fn().mockResolvedValue({ link: LINK, account }),
    currentWorkspace: vi.fn().mockResolvedValue({ link: LINK, account }),
    signOut: vi.fn().mockResolvedValue({ status: "signed_out" }),
    ...extra,
  } as unknown as ApiClient & WorkspaceApiClient;
  renderWithI18n(<ServerConfigProvider api={client}><AppShell api={client} /></ServerConfigProvider>, "en");
  return client;
}

type GoogleHook = { __pricorGooglePrompt?: (callback: (credential: string) => void) => void };
const installGoogle = (credential: string) => {
  (window as unknown as GoogleHook).__pricorGooglePrompt = (callback) => callback(credential);
};

const openMenu = async () => userEvent.click(await screen.findByRole("button", { name: /ana@example\.com/ }));
const openProfile = async () => {
  await openMenu();
  await userEvent.click(screen.getByRole("button", { name: "My profile" }));
};

beforeEach(() => {
  vi.mocked(leaveToLanding).mockClear();
  localStorage.clear();
});
afterEach(() => {
  delete (window as unknown as GoogleHook).__pricorGooglePrompt;
  window.history.replaceState(null, "", "/");
});

describe("account menu in the sidebar", () => {
  it("offers settings and no sign-out to an anonymous visitor", async () => {
    mount(null);
    expect(await screen.findByRole("button", { name: "Settings" }, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("keeps the options closed until the account is pressed, and Escape closes them", async () => {
    mount(ANA);
    const key = await screen.findByRole("button", { name: /ana@example\.com/ });
    expect(key).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();

    await userEvent.click(key);
    expect(key).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "My profile" })).toBeInTheDocument();

    screen.getByRole("button", { name: "Sign out" }).focus();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
    expect(key).toHaveFocus();
  });

  it("closes when the user presses anywhere else", async () => {
    mount(ANA);
    await openMenu();
    await userEvent.click(document.body);
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("signs out to the landing", async () => {
    const client = mount(ANA);
    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(leaveToLanding).toHaveBeenCalledTimes(1));
    expect(client.signOut).toHaveBeenCalledTimes(1);
  });

  it("stays and says so when signing out fails", async () => {
    mount(ANA, { signOut: vi.fn().mockRejectedValue(new Error("offline")) });
    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("We could not sign you out");
    expect(leaveToLanding).not.toHaveBeenCalled();
  });
});

describe("signing out from the format view with unsaved edits", () => {
  const column = { index: 0, name: "Code", samples: [], proposal: { source: "field:supplier_code", proposed_by: "rule", confidence: 1 }, source: "field:supplier_code", kind: "code" };
  const format = { getOutputFormat: vi.fn().mockResolvedValue({ name: "my-system.xlsx", state: "confirmed", fields: ["supplier_code"], columns: [column] }) };

  async function editThenSignOut() {
    await userEvent.click(await screen.findByRole("button", { name: /^Output format/ }));
    const name = await screen.findByLabelText("Name of column 1");
    await userEvent.type(name, " edited");
    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await userEvent.click(await screen.findByRole("button", { name: "Discard changes" }));
  }

  it("says so when it fails after the edits were discarded, and still protects them", async () => {
    const client = mount(ANA, { signOut: vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ status: "signed_out" }), ...format });
    await editThenSignOut();
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not sign you out");
    expect(leaveToLanding).not.toHaveBeenCalled();

    // The edits are still on screen, so leaving them asks again; a new try takes the message away.
    await openMenu();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Discard changes" }));
    await waitFor(() => expect(leaveToLanding).toHaveBeenCalledTimes(1));
    expect(client.signOut).toHaveBeenCalledTimes(2);
  });
});

describe("settings page", () => {
  it("shows the account and how it signs in, with the title focused", async () => {
    mount(ANA);
    await openProfile();

    const main = screen.getByRole("main");
    expect(within(main).getByRole("heading", { level: 1, name: "My profile" })).toHaveFocus();
    expect(within(main).getByText("ana@example.com")).toBeInTheDocument();
    expect(await within(main).findByText("Linked")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("opens from the address the landing links to, and leaves the address clean", async () => {
    window.history.replaceState(null, "", "/app#perfil");
    mount(ANA);
    expect(await screen.findByRole("heading", { level: 1, name: "My profile" })).toBeInTheDocument();
    expect(window.location.hash).toBe("");
  });

  it("gives a visitor without an account the preferences and a way to sign in", async () => {
    mount(null);
    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));

    const main = screen.getByRole("main");
    expect(within(main).getByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Sign in" })).toHaveLength(1);
    expect(within(main).getByRole("radio", { name: "Semicolon (;)" })).toBeInTheDocument();
  });

  it("does not call anyone signed out while it still does not know", async () => {
    window.history.replaceState(null, "", "/app#perfil");
    let answer: (info: { link: string; account: WorkspaceAccount }) => void = () => {};
    mount(ANA, { workspace: vi.fn().mockReturnValue(new Promise((resolve) => { answer = resolve; })) });
    expect(await screen.findByText("Looking up your account…")).toBeInTheDocument();
    expect(screen.queryByText(/You are not signed in/)).not.toBeInTheDocument();

    answer({ link: LINK, account: ANA });
    expect(await screen.findByText("Linked")).toBeInTheDocument();
    expect(screen.queryByText("Looking up your account…")).not.toBeInTheDocument();
  });

  it("offers to try again when the account could not be loaded", async () => {
    window.history.replaceState(null, "", "/app#perfil");
    const workspace = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ link: LINK, account: ANA });
    mount(ANA, { workspace });
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load your account");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Linked")).toBeInTheDocument();
  });

  it("changes the CSV separator at once", async () => {
    mount(ANA);
    await openProfile();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    expect(getStoredCsvDelimiter()).toBe("semicolon");
  });

  it("unlinks Google and shows what is left", async () => {
    const left: WorkspaceAccount = { email: "ana@example.com", sign_in_methods: ["password"] };
    const unlinkGoogleAccount = vi.fn().mockResolvedValue({ link: LINK, account: left });
    mount(ANA, { unlinkGoogleAccount });
    await openProfile();
    await userEvent.click(await screen.findByRole("button", { name: "Unlink Google" }));

    expect(await screen.findByText("Not linked")).toBeInTheDocument();
    expect(screen.getByText(/You unlinked Google/)).toHaveFocus();
    expect(unlinkGoogleAccount).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Unlink Google" })).not.toBeInTheDocument();
  });

  it("says so when Google could not be unlinked", async () => {
    mount(ANA, { unlinkGoogleAccount: vi.fn().mockRejectedValue(new Error("offline")) });
    await openProfile();
    await userEvent.click(await screen.findByRole("button", { name: "Unlink Google" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("We could not unlink Google");
    expect(screen.getByText("Linked")).toBeInTheDocument();
  });

  it("changes the password and keeps using the new link", async () => {
    const moved = { link: "https://pricor.test/#w=NewToken", account: ANA };
    const setPassword = vi.fn().mockRejectedValueOnce(new ApiError(401, "invalid_credentials", "no")).mockResolvedValue(moved);
    mount(ANA, { setPassword });
    await openProfile();
    await userEvent.click(await screen.findByRole("button", { name: "Change password" }));
    await userEvent.type(screen.getByLabelText("Current password"), "wrong-one");
    await userEvent.type(screen.getByLabelText(/^New password/), "a-longer-one");
    await userEvent.type(screen.getByLabelText("Repeat password"), "a-longer-two{Enter}");
    expect(screen.getByRole("alert")).toHaveTextContent("do not match");
    expect(setPassword).not.toHaveBeenCalled();

    await userEvent.clear(screen.getByLabelText("Repeat password"));
    await userEvent.type(screen.getByLabelText("Repeat password"), "a-longer-one{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("not the account's password");

    await userEvent.click(screen.getByRole("button", { name: "Save password" }));
    expect(await screen.findByText(/You changed your password/)).toHaveFocus();
    expect(setPassword).toHaveBeenLastCalledWith("AbCdEf", "a-longer-one", { password: "wrong-one" });
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    await userEvent.type(screen.getByLabelText("Current password"), "a-longer-one");
    await userEvent.type(screen.getByLabelText(/^New password/), "another-one");
    await userEvent.type(screen.getByLabelText("Repeat password"), "another-one{Enter}");
    await waitFor(() => expect(setPassword).toHaveBeenLastCalledWith("NewToken", "another-one", { password: "a-longer-one" }));
  });

  it("asks a Google account to create a password before unlinking", async () => {
    installGoogle("google-again");
    const only: WorkspaceAccount = { email: "ana@example.com", sign_in_methods: ["google"] };
    const setPassword = vi.fn().mockResolvedValue({ link: LINK, account: ANA });
    mount(only, { setPassword, unlinkGoogleAccount: vi.fn() });
    await openProfile();
    expect(await screen.findByText(/create a password first/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Unlink Google" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Create password" }));
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    await userEvent.type(screen.getByLabelText(/^New password/), "a-longer-one");
    await userEvent.type(screen.getByLabelText("Repeat password"), "a-longer-one{Enter}");

    expect(await screen.findByText(/You created your password/)).toBeInTheDocument();
    expect(setPassword).toHaveBeenCalledExactlyOnceWith("AbCdEf", "a-longer-one", { credential: "google-again" });
    expect(screen.getByRole("button", { name: "Unlink Google" })).toBeInTheDocument();
  });

  it("links Google with the password, and names the email when it is another one", async () => {
    installGoogle("ana-google");
    const linkGoogle = vi.fn().mockRejectedValueOnce(new ApiError(409, "google_email_mismatch", "no")).mockResolvedValue({ link: LINK, account: ANA });
    mount({ email: "ana@example.com", sign_in_methods: ["password"] }, { linkGoogle });
    await openProfile();
    await userEvent.click(await screen.findByRole("button", { name: "Link Google" }));
    const form = within(screen.getByRole("form", { name: "Link Google" }));
    await userEvent.type(form.getByLabelText("Current password"), "a-longer-one");
    await userEvent.click(form.getByRole("button", { name: "Continue with Google" }));
    await userEvent.click(form.getByRole("button", { name: "Link Google" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the one for ana@example.com");

    await userEvent.click(form.getByRole("button", { name: "Continue with Google" }));
    await userEvent.click(form.getByRole("button", { name: "Link Google" }));
    expect(await screen.findByText("You linked your Google account.")).toHaveFocus();
    expect(linkGoogle).toHaveBeenLastCalledWith("AbCdEf", "ana-google", "a-longer-one");
  });

  it("closes a form with Escape and gives the focus back", async () => {
    mount(ANA, { setPassword: vi.fn() });
    await openProfile();
    const key = await screen.findByRole("button", { name: "Change password" });
    await userEvent.click(key);
    await userEvent.type(screen.getByLabelText("Current password"), "a{Escape}");
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
    expect(key).toHaveFocus();
  });

  it("tells the assistant which screen is open", async () => {
    const askAssistant = vi.fn().mockResolvedValue({ reply: "Ok", citations: [] });
    mount(ANA, { askAssistant } as Partial<WorkspaceApiClient>);
    await openProfile();
    await userEvent.click(within(screen.getByRole("navigation")).getByRole("button", { name: "Assistant" }));
    await userEvent.type(await screen.findByLabelText("Ask the Pricor assistant"), "How do I change my password?{Enter}");
    await waitFor(() => expect(askAssistant).toHaveBeenCalledWith(expect.objectContaining({ screen: "settings" })));
  });

  it("keeps the account off the upload screen", async () => {
    mount(ANA);
    await screen.findByRole("button", { name: /ana@example\.com/ });
    expect(within(screen.getByRole("main")).queryByText(/ana@example\.com/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /unlink/i })).not.toBeInTheDocument();
  });
});

describe("CSV separator kept in the account", () => {
  const preferences = (csv_delimiter: "comma" | "semicolon" | null) => ({
    getPreferences: vi.fn().mockResolvedValue({ csv_delimiter }),
    setPreferences: vi.fn().mockImplementation(async (next: object) => next),
  });

  it("uses the account's choice in a new browser", async () => {
    const saved = preferences("semicolon");
    mount(ANA, saved);
    await waitFor(() => expect(getStoredCsvDelimiter()).toBe("semicolon"));
    expect(saved.setPreferences).not.toHaveBeenCalled();
  });

  it("prefers the account's choice to an older one in this browser", async () => {
    localStorage.setItem("pricor.csvDelimiter", "semicolon");
    const saved = preferences("comma");
    mount(ANA, saved);
    await waitFor(() => expect(getStoredCsvDelimiter()).toBe("comma"));
    expect(saved.setPreferences).not.toHaveBeenCalled();
  });

  it("moves the choice made before signing in to the account", async () => {
    localStorage.setItem("pricor.csvDelimiter", "semicolon");
    const saved = preferences(null);
    mount(ANA, saved);
    await waitFor(() => expect(saved.setPreferences).toHaveBeenCalledWith({ csv_delimiter: "semicolon" }));
    expect(getStoredCsvDelimiter()).toBe("semicolon");
  });

  it("does not invent a choice when there is none", async () => {
    const saved = preferences(null);
    mount(ANA, saved);
    await waitFor(() => expect(saved.getPreferences).toHaveBeenCalledTimes(1));
    await openProfile();
    expect(saved.setPreferences).not.toHaveBeenCalled();
  });

  it("saves a change in the account", async () => {
    const saved = preferences("comma");
    mount(ANA, saved);
    await openProfile();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    await waitFor(() => expect(saved.setPreferences).toHaveBeenCalledWith({ csv_delimiter: "semicolon" }));
    expect(screen.getByText(/saved in your account/)).toBeInTheDocument();
  });

  it("keeps a change made while the account was still being read", async () => {
    let answer: (saved: { csv_delimiter: "comma" }) => void = () => {};
    const saved = { ...preferences(null), getPreferences: vi.fn(() => new Promise<{ csv_delimiter: "comma" }>((resolve) => { answer = resolve; })) };
    mount(ANA, saved);
    await openProfile();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    answer({ csv_delimiter: "comma" });
    await waitFor(() => expect(saved.setPreferences).toHaveBeenCalledWith({ csv_delimiter: "semicolon" }));
    expect(getStoredCsvDelimiter()).toBe("semicolon");
  });

  it("says so when the change could not be saved, and keeps it in this browser", async () => {
    const saved = { ...preferences("comma"), setPreferences: vi.fn().mockRejectedValue(new Error("offline")) };
    mount(ANA, saved);
    await openProfile();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    expect(await screen.findByText(/could not save it in your account/)).toBeInTheDocument();
    expect(getStoredCsvDelimiter()).toBe("semicolon");
  });

  it("saves a choice that could not be saved the next time the app opens", async () => {
    const offline = { ...preferences("comma"), setPreferences: vi.fn().mockRejectedValue(new Error("offline")) };
    mount(ANA, offline);
    await openProfile();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    await screen.findByText(/could not save it in your account/);
    cleanup();

    const back = preferences("comma");
    mount(ANA, back);
    await waitFor(() => expect(back.setPreferences).toHaveBeenCalledWith({ csv_delimiter: "semicolon" }));
    expect(getStoredCsvDelimiter()).toBe("semicolon");
    cleanup();

    // Once saved, the account decides again.
    mount(ANA, preferences("comma"));
    await waitFor(() => expect(getStoredCsvDelimiter()).toBe("comma"));
  });

  it("does not save one account's pending choice in another account", async () => {
    const offline = { ...preferences("comma"), setPreferences: vi.fn().mockRejectedValue(new Error("offline")) };
    mount(ANA, offline);
    await openProfile();
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    await screen.findByText(/could not save it in your account/);
    cleanup();

    const other = preferences("comma");
    mount({ ...ANA, email: "beto@example.com" }, other);
    await waitFor(() => expect(getStoredCsvDelimiter()).toBe("comma"));
    expect(other.setPreferences).not.toHaveBeenCalled();
  });

  it("leaves a visitor's choice in the browser", async () => {
    const saved = preferences("comma");
    mount(null, saved);
    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.click(screen.getByRole("radio", { name: "Semicolon (;)" }));
    expect(getStoredCsvDelimiter()).toBe("semicolon");
    expect(saved.getPreferences).not.toHaveBeenCalled();
    expect(saved.setPreferences).not.toHaveBeenCalled();
  });
});
