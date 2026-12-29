import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiClient, WorkspaceApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import type { WorkspaceAccount } from "../shared/api/types";
import { getStoredCsvDelimiter } from "../shared/lib/csvDelimiter";
import { leaveToLanding } from "../shared/lib/leaveToLanding";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

vi.mock("../shared/lib/leaveToLanding", () => ({ leaveToLanding: vi.fn() }));

const LINK = "https://pricor.test/#w=AbCdEf";
const ANA: WorkspaceAccount = { email: "ana@example.com", sign_in_methods: ["password", "google"] };

function mount(account: WorkspaceAccount | null, extra: Partial<WorkspaceApiClient> = {}) {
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

const openMenu = async () => userEvent.click(await screen.findByRole("button", { name: /ana@example\.com/ }));
const openProfile = async () => {
  await openMenu();
  await userEvent.click(screen.getByRole("button", { name: "My profile" }));
};

beforeEach(() => {
  vi.mocked(leaveToLanding).mockClear();
  localStorage.clear();
});
afterEach(() => window.history.replaceState(null, "", "/"));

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

  it("keeps the account off the upload screen", async () => {
    mount(ANA);
    await screen.findByRole("button", { name: /ana@example\.com/ });
    expect(within(screen.getByRole("main")).queryByText(/ana@example\.com/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /unlink/i })).not.toBeInTheDocument();
  });
});
