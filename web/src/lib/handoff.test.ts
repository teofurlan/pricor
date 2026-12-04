import { describe, expect, it } from "vitest";
import { HANDOFF_MAX_AGE_MS, clearHandoffParam, handoffExpected, indexedDbStore, saveHandoff, takeHandoff, type Handoff, type HandoffStore } from "./handoff";

function memoryStore(): HandoffStore {
  let held: Handoff | null = null;
  return {
    put: async (value) => { held = value; },
    take: async () => { const value = held; held = null; return value; },
  };
}

const fileHandoff = (createdAt: number): Handoff => ({ file: new File(["a"], "lista.csv"), supplierName: "Acme", note: "con IVA", createdAt });

describe("handoff", () => {
  it("expects a hand-off only when the landing opened /app?handoff", () => {
    expect(handoffExpected("?handoff")).toBe(true);
    expect(handoffExpected("?g=abc&handoff=1")).toBe(true);
    expect(handoffExpected("")).toBe(false);
    expect(handoffExpected("?g=abc")).toBe(false);
  });

  it("round-trips a file hand-off", async () => {
    const store = memoryStore();
    await saveHandoff(fileHandoff(1000), store);
    const taken = await takeHandoff(store, 2000);
    expect(taken?.file?.name).toBe("lista.csv");
    expect(taken?.supplierName).toBe("Acme");
    expect(taken?.note).toBe("con IVA");
  });

  it("round-trips a sample hand-off", async () => {
    const store = memoryStore();
    await saveHandoff({ sampleId: "demo-1", supplierName: "Acme", createdAt: 1000 }, store);
    expect((await takeHandoff(store, 1001))?.sampleId).toBe("demo-1");
  });

  it("deletes the entry as it is taken", async () => {
    const store = memoryStore();
    await saveHandoff(fileHandoff(1000), store);
    expect(await takeHandoff(store, 1001)).not.toBeNull();
    expect(await takeHandoff(store, 1002)).toBeNull();
  });

  it("discards a stale entry, and still deletes it", async () => {
    const store = memoryStore();
    await saveHandoff(fileHandoff(1000), store);
    expect(await takeHandoff(store, 1000 + HANDOFF_MAX_AGE_MS + 1)).toBeNull();
    expect(await takeHandoff(store, 1001)).toBeNull();
  });

  it("ignores an entry that has both or neither of file and sample", async () => {
    const store = memoryStore();
    await saveHandoff({ supplierName: "Acme", createdAt: 1000 }, store);
    expect(await takeHandoff(store, 1001)).toBeNull();
  });

  it("returns null instead of throwing when the storage fails", async () => {
    const broken: HandoffStore = { put: async () => { throw new Error("no"); }, take: async () => { throw new Error("no"); } };
    expect(await takeHandoff(broken)).toBeNull();
  });

  it("returns null when IndexedDB does not exist", async () => {
    // jsdom has no indexedDB: the default store throws and takeHandoff swallows it.
    expect(await takeHandoff()).toBeNull();
  });

  it("clears only the handoff query parameter from the URL", () => {
    window.history.replaceState(null, "", "/app?g=alpha&handoff=1#top");
    clearHandoffParam();
    expect(window.location.pathname + window.location.search + window.location.hash).toBe("/app?g=alpha#top");
    window.history.replaceState(null, "", "/app");
  });

  it("waits for IndexedDB transaction commit before confirming takeHandoff, and returns null on abort", async () => {
    function makeFakeIdb(outcome: "complete" | "abort") {
      let stored: Handoff | undefined = fileHandoff(1000);
      let triggerCommit!: () => void;
      const factory = {
        open: () => {
          const openReq: Record<string, unknown> = {};
          const db = {
            createObjectStore: () => undefined,
            close: () => undefined,
            transaction: () => {
              const tx: Record<string, unknown> = { error: new Error("tx aborted") };
              const objectStore = {
                get: () => {
                  const req: Record<string, unknown> = { result: stored };
                  queueMicrotask(() => (req.onsuccess as (() => void) | undefined)?.());
                  return req;
                },
                delete: () => {
                  const req: Record<string, unknown> = { result: undefined };
                  queueMicrotask(() => {
                    stored = undefined;
                    (req.onsuccess as (() => void) | undefined)?.();
                  });
                  return req;
                },
              };
              tx.objectStore = () => objectStore;
              triggerCommit = () => {
                if (outcome === "complete") (tx.oncomplete as (() => void) | undefined)?.();
                else (tx.onabort as (() => void) | undefined)?.();
              };
              return tx;
            },
          };
          openReq.result = db;
          queueMicrotask(() => (openReq.onsuccess as (() => void) | undefined)?.());
          return openReq;
        },
      } as unknown as IDBFactory;
      return { factory, triggerCommit: () => triggerCommit() };
    }

    // 1. Does not resolve until tx.oncomplete fires
    const okIdb = makeFakeIdb("complete");
    let settled = false;
    const pendingTake = takeHandoff(indexedDbStore(okIdb.factory), 1001).then((res) => {
      settled = true;
      return res;
    });
    await new Promise((r) => setTimeout(r, 15));
    expect(settled).toBe(false);
    okIdb.triggerCommit();
    expect((await pendingTake)?.supplierName).toBe("Acme");

    // 2. Returns null if the transaction aborts after request.onsuccess
    const abortIdb = makeFakeIdb("abort");
    const abortedTake = takeHandoff(indexedDbStore(abortIdb.factory), 1001);
    await new Promise((r) => setTimeout(r, 15));
    abortIdb.triggerCommit();
    expect(await abortedTake).toBeNull();
  });
});
