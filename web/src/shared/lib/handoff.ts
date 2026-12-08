/**
 * One pending hand-off from the landing page to the app: the file (or the sample) the visitor
 * chose there, plus the supplier and the optional note. It lives in IndexedDB because a File
 * survives the structured clone and sessionStorage cannot hold it. It is taken exactly once.
 */

export interface Handoff {
  /** Exactly one of `file` or `sampleId`. */
  file?: File;
  sampleId?: string;
  supplierName: string;
  note?: string;
  createdAt: number;
}

/** A hand-off older than this is stale: the visitor wandered off and would not expect it. */
export const HANDOFF_MAX_AGE_MS = 10 * 60 * 1000;

/** The landing opens `/app?handoff` after saving one, so the app starts on the upload view instead of flashing Home. */
export const HANDOFF_PARAM = "handoff";

export function handoffExpected(search: string = typeof location === "undefined" ? "" : location.search): boolean {
  return new URLSearchParams(search).has(HANDOFF_PARAM);
}

/** Removes `?handoff` from the current URL once consumed so a later reload does not re-enter hand-off mode. */
export function clearHandoffParam(): void {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  if (!params.has(HANDOFF_PARAM)) return;
  params.delete(HANDOFF_PARAM);
  const query = params.toString();
  window.history.replaceState(
    window.history.state,
    "",
    window.location.pathname + (query ? `?${query}` : "") + window.location.hash,
  );
}

/** The smallest storage the module needs; the default one is IndexedDB, tests pass their own. */
export interface HandoffStore {
  put(value: Handoff): Promise<void>;
  /** Reads and deletes in one step; null when there is nothing. */
  take(): Promise<Handoff | null>;
}

const DB_NAME = "pricor-handoff";
const STORE = "handoff";
const KEY = "pending";

function request<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function open(factory: IDBFactory): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const opening = factory.open(DB_NAME, 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore(STORE);
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
    opening.onblocked = () => reject(new Error("IndexedDB is blocked"));
  });
}

/** The IndexedDB-backed store. It throws when IndexedDB is missing; the callers handle that. */
export function indexedDbStore(factory: IDBFactory | undefined = typeof indexedDB === "undefined" ? undefined : indexedDB): HandoffStore {
  async function transaction<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => Promise<T>): Promise<T> {
    if (!factory) throw new Error("IndexedDB is unavailable");
    const db = await open(factory);
    try {
      const tx = db.transaction(STORE, mode);
      const committed = new Promise<void>((resolve, reject) => {
        tx.oncomplete = () => resolve();
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB transaction aborted"));
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB transaction failed"));
      });
      const [result] = await Promise.all([work(tx.objectStore(STORE)), committed]);
      return result;
    } finally {
      db.close();
    }
  }
  return {
    put: (value) => transaction("readwrite", async (store) => { await request(store.put(value, KEY)); }),
    // Read then delete inside one readwrite transaction, so two tabs cannot both take it.
    take: () => transaction("readwrite", async (store) => {
      const value = await request(store.get(KEY));
      if (value !== undefined) await request(store.delete(KEY));
      return (value as Handoff | undefined) ?? null;
    }),
  };
}

/** Keeps the hand-off for the app. Rejects when storage is unavailable so the caller can fall back. */
export function saveHandoff(handoff: Handoff, store: HandoffStore = indexedDbStore()): Promise<void> {
  return store.put(handoff);
}

/** The pending hand-off, removed as it is read; null when there is none, it is stale, or storage fails. */
export async function takeHandoff(store?: HandoffStore, now: number = Date.now()): Promise<Handoff | null> {
  try {
    const found = await (store ?? indexedDbStore()).take();
    if (!found) return null;
    if (typeof found.createdAt !== "number" || now - found.createdAt > HANDOFF_MAX_AGE_MS) return null;
    if (!found.file === !found.sampleId) return null;
    return found;
  } catch {
    return null;
  }
}
