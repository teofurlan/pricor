import { appAssetUrls, preloadApp } from "./preload";
import { pointOnWire, scrollProgress, stepFor, wirePath } from "./mapping";
import { CELL, columnOrigin, samplePrices, snapToCell } from "./texture";

describe("appAssetUrls", () => {
  it("collects every built asset the app page references, once", () => {
    const html = `<link rel="stylesheet" href="/_astro/styles.A1.css">
      <astro-island component-url="/_astro/AppIsland.B2.js" renderer-url="/_astro/client.C3.js"></astro-island>
      <script type="module" src="/_astro/client.C3.js"></script>
      <link rel="icon" href="/favicon.svg">`;
    expect(appAssetUrls(html)).toEqual(["/_astro/styles.A1.css", "/_astro/AppIsland.B2.js", "/_astro/client.C3.js"]);
  });

  it("finds nothing in an unexpected page", () => {
    expect(appAssetUrls("<p>Pricor is running, but the web app has not been built yet.</p>")).toEqual([]);
  });
});

describe("scrollProgress", () => {
  it("goes from 0 when the section reaches the top to 1 when its end reaches the bottom", () => {
    expect(scrollProgress(200, 3000, 1000)).toBe(0);
    expect(scrollProgress(0, 3000, 1000)).toBe(0);
    expect(scrollProgress(-1000, 3000, 1000)).toBe(0.5);
    expect(scrollProgress(-2000, 3000, 1000)).toBe(1);
    expect(scrollProgress(-2600, 3000, 1000)).toBe(1);
  });

  it("treats a section no taller than the viewport as done once it is in view", () => {
    expect(scrollProgress(0, 800, 1000)).toBe(1);
    expect(scrollProgress(50, 800, 1000)).toBe(0);
  });
});

describe("stepFor", () => {
  it("splits the scroll into equal bands, one per step plus the empty start", () => {
    expect(stepFor(0, 5)).toBe(0);
    expect(stepFor(0.17, 5)).toBe(1);
    expect(stepFor(0.5, 5)).toBe(3);
    expect(stepFor(0.99, 5)).toBe(5);
    expect(stepFor(1, 5)).toBe(5);
  });
});

describe("wirePath", () => {
  it("leaves the supplier column straight down and enters the store column straight down", () => {
    expect(wirePath({ x: 10, y: 0 }, { x: 90, y: 200 })).toBe("M 10 0 C 10 100, 90 100, 90 200");
  });
});

describe("pointOnWire", () => {
  const a = { x: 10, y: 0 };
  const b = { x: 90, y: 200 };

  it("starts and ends at the two columns", () => {
    expect(pointOnWire(a, b, 0)).toEqual(a);
    expect(pointOnWire(a, b, 1)).toEqual(b);
  });

  it("crosses the middle halfway down", () => {
    expect(pointOnWire(a, b, 0.5)).toEqual({ x: 50, y: 100 });
  });
});

describe("preloadApp", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks the server to warm up at once, with a request that survives leaving the page", () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    preloadApp();

    expect(fetchMock).toHaveBeenCalledWith("/warm-up", { method: "POST", keepalive: true });
  });
});

describe("texture", () => {
  it("snaps a position to the start of the cell that holds it, on both sides of the origin", () => {
    expect(snapToCell(130, 0, 32)).toBe(128);
    expect(snapToCell(128, 0, 32)).toBe(128);
    expect(snapToCell(700, 656, CELL.width)).toBe(656);
    expect(snapToCell(600, 656, CELL.width)).toBe(528);
  });

  it("centres a column on the page", () => {
    expect(columnOrigin(1440)).toBe(720 - CELL.width / 2);
  });

  it("writes prices the way an Argentine list does, the same every time", () => {
    const prices = samplePrices(40);
    expect(prices).toEqual(samplePrices(40));
    for (const price of prices) expect(price).toMatch(/^\d{1,3}(\.\d{3})*,\d{2}$/);
  });
});
