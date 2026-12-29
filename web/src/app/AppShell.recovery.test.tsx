import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ServerConfigProvider } from "../shared/api/serverConfig";
import { renderWithI18n } from "../test/render";
import { AppShell } from "./AppShell";

const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** A hosted server on a first visit: data requests are refused until `GET /workspace` has answered. */
function hosted() {
  const server = { reachable: false, cookie: false, opened: 0 };
  const api = createApiClient(async (input) => {
    const path = String(input);
    if (path === "/config") return reply(200, { model_provider: "gemini", demo: true, workspaces: true });
    if (path === "/workspace") {
      server.opened += 1;
      if (!server.reachable) throw new TypeError("Failed to fetch");
      server.cookie = true;
      return reply(200, { link: "https://pricor.test/#w=AbCdEf" });
    }
    if (path === "/events") return new Response(null, { status: 204 });
    if (!server.cookie) return reply(401, { error: { code: "workspace_required", message: "open the app first" } });
    if (path === "/activity") return reply(200, { imports: [], suppliers: [] });
    if (path === "/memories") return reply(200, []);
    if (path === "/assistant/ask") return reply(200, { reply: "Here to help.", citations: [] });
    return reply(404, { error: { code: "output_format_not_found", message: "none" } });
  });
  renderWithI18n(<ServerConfigProvider api={api}><AppShell api={api} /></ServerConfigProvider>, "en");
  return server;
}

beforeEach(() => window.history.replaceState(null, "", "/app"));

describe("recovering from a failed workspace request", () => {
  it("opens the workspace again when Home is retried", async () => {
    const server = hosted();
    const retry = await screen.findByRole("button", { name: /try again|retry/i });
    server.reachable = true;
    const before = server.opened;
    await userEvent.click(retry);
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(server.opened).toBe(before + 1);
  });

  it("keeps the assistant conversation when a question opens the workspace", async () => {
    const server = hosted();
    await screen.findByRole("alert");
    server.reachable = true;
    await userEvent.click(screen.getByRole("button", { name: /assistant/i }));
    await userEvent.type(screen.getByPlaceholderText(/ask about/i), "What now?");
    await userEvent.click(screen.getByRole("button", { name: /^ask$/i }));
    expect(await screen.findByText("Here to help.")).toBeInTheDocument();
    expect(screen.getByText("What now?")).toBeInTheDocument();
  });
});
