import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiClient, WorkspaceApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import { leaveToLanding } from "../shared/lib/leaveToLanding";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

vi.mock("../shared/lib/leaveToLanding", () => ({ leaveToLanding: vi.fn() }));

function mount(account: { email: string } | null, signOut = vi.fn().mockResolvedValue({ status: "signed_out" })) {
  const client = {
    listSheets: vi.fn().mockResolvedValue([]),
    config: vi.fn().mockResolvedValue({ model_provider: "gemini", demo: true, workspaces: true }),
    workspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/#w=AbCdEf", account }),
    signOut,
  } as unknown as ApiClient & WorkspaceApiClient;
  renderWithI18n(<ServerConfigProvider api={client}><AppShell api={client} /></ServerConfigProvider>, "en");
  return client;
}

describe("account in the sidebar", () => {
  beforeEach(() => vi.mocked(leaveToLanding).mockClear());

  it("offers no sign-out to an anonymous visitor", async () => {
    const client = mount(null);
    await waitFor(() => expect(client.workspace).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("shows the email and signs out to the landing", async () => {
    const client = mount({ email: "ana@example.com" });
    expect(await screen.findByText("ana@example.com")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(leaveToLanding).toHaveBeenCalledTimes(1));
    expect(client.signOut).toHaveBeenCalledTimes(1);
  });

  it("stays and says so when signing out fails", async () => {
    mount({ email: "ana@example.com" }, vi.fn().mockRejectedValue(new Error("offline")));

    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("We could not sign you out");
    expect(leaveToLanding).not.toHaveBeenCalled();
  });
});
