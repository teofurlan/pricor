import { appAssetUrls, preloadApp } from "./preload";
import { LIVE_QUERY, initMapping, pointOnWire, scrollProgress, stepFor, wirePath, pinOffset } from "./mapping";
import { CELL, columnOrigin, initTexture, samplePrices, snapToCell } from "./texture";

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

describe("initTexture", () => {
  // A media query whose answer the test can change, notifying its listeners as a browser does.
  function fakeQuery(matches: boolean) {
    const listeners = new Set<() => void>();
    return {
      matches,
      addEventListener: (_: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
      set(value: boolean) {
        this.matches = value;
        for (const listener of listeners) listener();
      },
    };
  }

  function movePointer() {
    const event = new MouseEvent("pointermove", { clientX: 40, clientY: 40 });
    Object.defineProperty(event, "pointerType", { value: "mouse" });
    window.dispatchEvent(event);
  }

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("stops answering the pointer when reduced motion is turned on, and answers again when it is off", () => {
    const fine = fakeQuery(true);
    const still = fakeQuery(false);
    vi.stubGlobal("matchMedia", (query: string) => (query.includes("reduced-motion") ? still : fine));
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const layer = document.createElement("div");

    initTexture(layer);
    movePointer();
    expect(layer.classList.contains("is-aware")).toBe(true);

    still.set(true);
    expect(layer.classList.contains("is-aware")).toBe(false);
    movePointer();
    expect(layer.classList.contains("is-aware")).toBe(false);

    still.set(false);
    movePointer();
    expect(layer.classList.contains("is-aware")).toBe(true);
    still.set(true);
  });
});

describe("mapping pin", () => {
  it("sticks at the top when the stage fits the viewport", () => {
    expect(pinOffset(815, 815, 65, 320)).toBe(0);
  });

  it("scrolls on until the bottom of a taller stage shows", () => {
    expect(pinOffset(1064, 815, 65, 323)).toBe(-249);
  });

  it("keeps the supplier lists below the top bar on short screens", () => {
    expect(pinOffset(1064, 760, 65, 323)).toBe(-258);
  });

  it("shows the full tree below the top bar at 650 px viewport height when compact", () => {
    expect(pinOffset(770, 650, 65, 275)).toBe(-120);
  });
});

describe("mapping live query", () => {
  function matchesViewport(query: string, width: number, height: number, reducedMotion = false): boolean {
    const minWidth = Number(query.match(/\(min-width:\s*(\d+)px\)/)?.[1] ?? 0);
    const minHeight = Number(query.match(/\(min-height:\s*(\d+)px\)/)?.[1] ?? 0);
    const needsMotion = query.includes("(prefers-reduced-motion: no-preference)");
    return width >= minWidth && height >= minHeight && (!needsMotion || !reducedMotion);
  }

  it("runs on shorter desktop screens such as 1280 x 650", () => {
    expect(matchesViewport(LIVE_QUERY, 1280, 650)).toBe(true);
    expect(matchesViewport(LIVE_QUERY, 1440, 900)).toBe(true);
  });

  it("stays off on small widths, very short viewports, and reduced motion", () => {
    expect(matchesViewport(LIVE_QUERY, 720, 650)).toBe(false);
    expect(matchesViewport(LIVE_QUERY, 375, 812)).toBe(false);
    expect(matchesViewport(LIVE_QUERY, 844, 390)).toBe(false);
    expect(matchesViewport(LIVE_QUERY, 1280, 650, true)).toBe(false);
  });
});

describe("initMapping", () => {
  function fakeQuery(matches: boolean) {
    const listeners = new Set<() => void>();
    return {
      matches,
      addEventListener: (_: string, listener: () => void) => listeners.add(listener),
      removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
      set(value: boolean) {
        this.matches = value;
        for (const listener of listeners) listener();
      },
    };
  }

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("toggles live mode and clears pinned state when the media query changes", () => {
    const query = fakeQuery(true);
    vi.stubGlobal("matchMedia", () => query);
    vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
    const page = document.createElement("div");
    page.className = "landing";
    page.innerHTML = `<section class="mapping"><div class="mapping__stage"><div class="tree__sources"></div><span data-at="1"></span></div></section>`;
    const section = page.querySelector<HTMLElement>(".mapping")!;
    const stage = page.querySelector<HTMLElement>(".mapping__stage")!;
    vi.spyOn(stage, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 1120, 650));
    vi.spyOn(section, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -100, 1120, 1430));

    initMapping(section);
    expect(section.classList.contains("is-live")).toBe(true);
    expect(page.classList.contains("is-pinned")).toBe(true);

    query.set(false);
    expect(section.classList.contains("is-live")).toBe(false);
    expect(page.classList.contains("is-pinned")).toBe(false);
  });
});
