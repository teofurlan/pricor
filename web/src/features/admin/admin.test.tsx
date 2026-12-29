import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "../../shared/api/client";
import { createApiClient } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { AdminContainer } from "./AdminContainer";
import { argentineDay, total } from "./totals";

let signIn: (response: { credential?: string }) => void;
type Settle = { resolve(value: unknown): void; reject(error: unknown): void };

beforeEach(() => {
  vi.stubGlobal("google", {
    accounts: {
      id: {
        initialize: (options: { callback: typeof signIn }) => (signIn = options.callback),
        renderButton: (parent: HTMLElement) => parent.append(document.createElement("button")),
      },
    },
  });
});
afterEach(() => vi.unstubAllGlobals());

const today = argentineDay(new Date());
const start = async (usage: ReturnType<typeof vi.fn>, clientId: string | undefined = "client") => {
  const config = vi.fn().mockResolvedValue({ google_client_id: clientId });
  renderWithI18n(<AdminContainer api={{ config, usage } as never} />, "es");
  await act(async () => {});
};
const enter = () => act(async () => signIn({ credential: "id-token" }));

describe("totals", () => {
  const days = { "2026-12-01": { visit: 4 }, "2026-12-22": { visit: 2 }, "2026-12-28": { visit: 1 } };

  it("counts the last days including today, in Argentina", () => {
    const now = new Date("2026-12-29T02:00:00Z");
    expect(total(days, "visit", 7, now)).toBe(3);
    expect(total(days, "visit", 30, now)).toBe(7);
    expect(total(days, "visit", null, now)).toBe(7);
  });
});

describe("AdminContainer", () => {
  it("shows the totals only after signing in, sending the token", async () => {
    const usage = vi.fn().mockResolvedValue({ days: { [today]: { visit: 3, approved: 1 } } });
    await start(usage);
    expect(usage).not.toHaveBeenCalled();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();

    await enter();

    expect(usage).toHaveBeenCalledWith("id-token");
    const row = within(screen.getByRole("table", { name: "Resumen" })).getByRole("row", { name: /App abierta/ });
    expect(within(row).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["3", "3", "3"]);
  });

  it("starts the funnel at the landing page", async () => {
    await start(vi.fn().mockResolvedValue({ days: { [today]: { landing_visit: 8, visit: 3 } } }));
    await enter();

    const summary = within(screen.getByRole("table", { name: "Resumen" }));
    const [first, second] = summary.getAllByRole("row").filter((row) => within(row).queryAllByRole("cell").length > 0);
    expect(first).toHaveAccessibleName(/^Visitas a la portada 8/);
    expect(second).toHaveAccessibleName(/^App abierta 3/);
    const daily = within(screen.getByRole("region", { name: "Día por día" }));
    expect(daily.getAllByRole("columnheader")[1]).toHaveTextContent("Visitas a la portada");
  });

  it.each([
    [403, "Esa cuenta no puede ver estos totales."],
    [401, "La sesión venció."],
    [404, "no están activados"],
    [503, "No se pudieron cargar los totales."],
  ])("explains a %i answer and shows no numbers", async (status, message) => {
    await start(vi.fn().mockRejectedValue(new ApiError(status, "x", "x")));
    await enter();

    expect(screen.getByText(new RegExp(message))).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("says when nothing was counted and forgets the token on sign-out", async () => {
    await start(vi.fn().mockResolvedValue({ days: {} }));
    await enter();
    expect(screen.getByText(/Todavía no hay nada contado/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Salir" }));

    expect(screen.getByText(/Ingresá con la cuenta de Google/)).toBeInTheDocument();
  });

  it.each([
    ["totals", (settle: Settle) => settle.resolve({ days: { [today]: { visit: 9 } } })],
    ["an error", (settle: Settle) => settle.reject(new ApiError(503, "x", "x"))],
  ])("stays signed out when %s arrives after signing out", async (_, answer) => {
    let settle!: Settle;
    const usage = vi.fn()
      .mockResolvedValueOnce({ days: { [today]: { visit: 1 } } })
      .mockImplementationOnce(() => new Promise((resolve, reject) => (settle = { resolve, reject })));
    await start(usage);
    await enter();
    await userEvent.click(screen.getByRole("button", { name: "Actualizar totales" }));
    await userEvent.click(screen.getByRole("button", { name: "Salir" }));

    await act(async () => answer(settle));

    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByText(/Ingresá con la cuenta de Google/)).toBeInTheDocument();
  });

  it("is off on a server without Google sign-in", async () => {
    const usage = vi.fn();
    await start(usage, "");
    expect(screen.getByText(/no están activados/)).toBeInTheDocument();
  });

  it("sends the token in the Authorization header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ days: {} })));
    await createApiClient(fetchMock).usage("id-token");

    expect(fetchMock.mock.calls[0]).toEqual(["/usage", { headers: { Authorization: "Bearer id-token" } }]);
  });
});
