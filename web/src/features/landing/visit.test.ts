import { countLandingVisit } from "./visit";

const root = document.documentElement;
let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
  root.removeAttribute("data-leaving");
  delete (document as { prerendering?: boolean }).prerendering;
});

const prerendering = (value: boolean) =>
  Object.defineProperty(document, "prerendering", { value, configurable: true });

describe("countLandingVisit", () => {
  it("records one visit without a group, with a request that survives leaving the page", () => {
    countLandingVisit();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/events");
    expect(init).toMatchObject({ method: "POST", keepalive: true });
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ event: "landing_visit", group: null });
  });

  it("records nothing when an old link only passes through to the app", () => {
    root.setAttribute("data-leaving", "");
    countLandingVisit();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("waits until a page loaded in advance is opened, and counts it once", () => {
    prerendering(true);
    countLandingVisit();
    expect(fetchMock).not.toHaveBeenCalled();

    prerendering(false);
    document.dispatchEvent(new Event("prerenderingchange"));
    document.dispatchEvent(new Event("prerenderingchange"));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("ignores a failed request", async () => {
    const failure = Promise.reject(new TypeError("offline"));
    const caught = vi.spyOn(failure, "catch");
    fetchMock.mockReturnValue(failure);
    expect(() => countLandingVisit()).not.toThrow();
    expect(caught).toHaveBeenCalled();
  });
});
