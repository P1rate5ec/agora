/**
 * IndexedDB plumbing for the sealed archive (vault.ts): plain get/put on three stores, durable transactions, a lock
 * shared by every tab, and a "something changed" signal between tabs. Everything written here is already encrypted,
 * apart from the few columns the browser needs for ordering and expiry (documented in vault.ts).
 */
import { deviceKey } from "@/lib/keystore/keystore";
import { SecureError } from "./base";

const DB_NAME = "agora-securemsg";
export type StoreName = "state" | "msgs" | "seen" | "held";

let dbPromise: Promise<IDBDatabase> | null = null;
let dbFactory: IDBFactory | null = null;

export function openDb(): Promise<IDBDatabase> {
  const f = globalThis.indexedDB;
  if (!f) return Promise.reject(new SecureError("storage_blocked", "This browser is blocking storage, so secure messages cannot be kept here. Private windows often do this."));
  if (dbPromise && dbFactory === f) return dbPromise;
  dbFactory = f;
  const p = new Promise<IDBDatabase>((resolve, reject) => {
    const req = f.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      db.createObjectStore("state"); // key: owner
      const msgs = db.createObjectStore("msgs", { keyPath: ["owner", "id"] });
      msgs.createIndex("thread", ["owner", "thread", "seq"]);
      msgs.createIndex("exp", "exp"); // rows without `exp` are not indexed
      const seen = db.createObjectStore("seen", { keyPath: ["owner", "id"] });
      seen.createIndex("at", "at");
      db.createObjectStore("held", { keyPath: ["owner", "id"] });
    };
    req.onsuccess = () => {
      req.result.onversionchange = () => { req.result.close(); dbPromise = null; };
      resolve(req.result);
    };
    req.onerror = () => reject(storageError(req.error));
  });
  dbPromise = p;
  p.catch(() => { dbPromise = null; });
  return p;
}
export async function closeDb(): Promise<void> {
  const p = dbPromise;
  dbPromise = null;
  if (p) (await p.catch(() => null))?.close();
}

export function storageError(e: unknown): Error {
  if (e instanceof SecureError) return e;
  const name = (e as { name?: string } | null)?.name;
  if (name === "QuotaExceededError") {
    return new SecureError("storage_full", "This browser has no room left for secure messages. Delete old conversations here, or free up space on this device. New messages wait on Agora until then.");
  }
  return new SecureError("storage_blocked", "This browser could not read or save secure messages. Close other Agora tabs and try again.");
}

/** One transaction over the named stores. Resolves only when the browser reports the data as committed ("strict"
 * asks it to flush to disk first), so a caller may then tell the server to delete its copy. */
export async function tx<T>(stores: StoreName[], mode: IDBTransactionMode, fn: (s: (n: StoreName) => IDBObjectStore, abort: (e: Error) => void) => T): Promise<T> {
  const db = await openDb();
  return new Promise<T>((resolve, reject) => {
    let t: IDBTransaction;
    let out: T;
    let failure: Error | null = null;
    try {
      t = db.transaction(stores, mode, mode === "readwrite" ? { durability: "strict" } : undefined);
      t.oncomplete = () => resolve(out);
      t.onerror = () => reject(failure ?? storageError(t.error));
      t.onabort = () => reject(failure ?? storageError(t.error));
      out = fn((n) => t.objectStore(n), (e) => { failure = e; t.abort(); });
    } catch (e) {
      if (e instanceof SecureError) { reject(e); return; }
      if ((e as { name?: string }).name === "InvalidStateError") dbPromise = null;
      reject(storageError(e));
    }
  });
}
export async function get<T>(store: StoreName, key: IDBValidKey): Promise<T | undefined> {
  const r = await tx([store], "readonly", (s) => ({ req: s(store).get(key) as IDBRequest<T | undefined> }));
  return r.req.result;
}
export async function getAll<T>(store: StoreName, range: IDBKeyRange): Promise<T[]> {
  const r = await tx([store], "readonly", (s) => ({ req: s(store).getAll(range) as IDBRequest<T[]> }));
  return r.req.result;
}
/** Can this browser keep anything at all? Asked before Agora is told about a new device. */
export async function probeStorage(): Promise<void> {
  await deviceKey().catch((e: unknown) => { throw storageError(e); });
  await tx(["state"], "readwrite", (s) => { s("state").put(1, "probe"); s("state").delete("probe"); });
}
/** Every row of one account: keys are [owner, id]. */
export function ownerRange(owner: string): IDBKeyRange {
  return IDBKeyRange.bound([owner], [owner, []]);
}

const queues = new Map<string, Promise<unknown>>();
/** Run `fn` alone across all tabs of this browser (Web Locks), or alone in this tab where locks do not exist. */
export async function withLock<T>(name: string, fn: () => Promise<T>): Promise<T> {
  const locks = (globalThis.navigator as Navigator | undefined)?.locks;
  if (locks?.request) return (await locks.request(`agora.securemsg.${name}`, fn)) as T;
  const before = queues.get(name) ?? Promise.resolve();
  const run = before.catch(() => undefined).then(fn);
  const tail = run.catch(() => undefined);
  queues.set(name, tail);
  try {
    return await run;
  } finally {
    if (queues.get(name) === tail) queues.delete(name);
  }
}

export type TabSignal = "changed" | "erased" | "locked";
const inTab = new Set<{ owner: string; fn: (s: TabSignal) => void; self: object }>();
/** Tell every other open copy of this archive (other tabs, and other objects in this tab) that it changed. */
export function signal(owner: string, self: object, s: TabSignal): void {
  for (const l of [...inTab]) if (l.owner === owner && l.self !== self) l.fn(s);
  if (typeof BroadcastChannel === "undefined") return;
  const c = new BroadcastChannel(`agora.securemsg.${owner}`);
  c.postMessage(s);
  c.close();
}
export function onSignal(owner: string, self: object, fn: (s: TabSignal) => void): () => void {
  const entry = { owner, fn, self };
  inTab.add(entry);
  let c: BroadcastChannel | null = null;
  if (typeof BroadcastChannel !== "undefined" && typeof window !== "undefined" && typeof window.addEventListener === "function") {
    c = new BroadcastChannel(`agora.securemsg.${owner}`);
    c.onmessage = (e: MessageEvent<unknown>) => {
      if (e.data === "changed" || e.data === "erased" || e.data === "locked") fn(e.data);
    };
  }
  return () => { inTab.delete(entry); c?.close(); };
}
