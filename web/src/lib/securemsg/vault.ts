/**
 * The sealed archive on this device. One random archive key encrypts everything; it is itself wrapped with a key made
 * from the passphrase (Argon2id, kdf.ts) and the wrapped copy is sealed again by the browser's non-extractable device
 * key (lib/keystore). Messages are separate records, so one more message never rewrites the others and two tabs cannot
 * overwrite each other's mail: every change is applied to the latest state in one transaction, or retried.
 *
 * Readable without the passphrase (by someone with this browser profile): the account and device id, how many messages
 * and conversations there are, their rough sizes and order, when messages arrived (to the seen-marks), and when
 * disappearing ones end (so they are erased even while locked).
 */
import { deleteSecret, getSecretJson, putSecretJson } from "@/lib/keystore/keystore";
import { SecureError, b64d, b64e, randomBytes, utf8, type Bytes } from "./base";
import { get, getAll, ownerRange, signal, storageError, tx, withLock } from "./db";
import { kdfOk, newKdf, passphraseKey, type KdfParams } from "./kdf";
import type { HeldItem, StoredMessage, VaultState } from "./types";

export interface Header { v: 2; user_id: string; device_id: string; mode: string; kdf: KdfParams; iv: string; wrapped: string }
interface Sealed { iv: Bytes; ct: Bytes }
interface StateRow extends Sealed { rev: number }
interface MsgRow extends Sealed { owner: string; id: string; thread: string; seq: number; exp?: number }
export interface Loaded extends StoredMessage { key: string; seq: number }
export interface Changes {
  put?: StoredMessage[];
  /** Keys (messageKey) to delete. */
  drop?: string[];
  seen?: { key: string; at: number }[];
  hold?: { key: string; item: HeldItem }[];
  unhold?: string[];
}
const headerName = (user: string) => `securemsg/archive/${user}`;
const dec = new TextDecoder("utf-8", { fatal: true });
/** Remember seen messages a little longer than a message may be in transit (contract: at least 32 days after sent). */
export const TOMBSTONE_MS = 40 * 86400_000;

export async function readHeader(user: string): Promise<Header | null> {
  const h = await getSecretJson<Header>(headerName(user)).catch(() => { throw new SecureError("damaged", "The secure-messages record in this browser is damaged and cannot be opened."); });
  return h && h.v === 2 && kdfOk(h.kdf) ? h : null;
}

async function wrapKey(raw: Bytes, passphrase: string, meta: { user_id: string; device_id: string; mode: string }): Promise<Header> {
  const kdf = newKdf();
  const iv = randomBytes(12);
  const kek = await passphraseKey(passphrase, kdf);
  const wrapped = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: utf8(`agora-securemsg/archive-key/v2|${meta.user_id}`) }, kek, raw));
  return { v: 2, ...meta, kdf, iv: b64e(iv), wrapped: b64e(wrapped) };
}
async function unwrapKey(h: Header, passphrase: string): Promise<Bytes> {
  const kek = await passphraseKey(passphrase, h.kdf);
  try {
    return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64d(h.iv), additionalData: utf8(`agora-securemsg/archive-key/v2|${h.user_id}`) }, kek, b64d(h.wrapped)));
  } catch {
    throw new SecureError("wrong_passphrase", "That passphrase is not right. Nothing was changed.");
  }
}

export class Vault {
  private rev = 0;
  private names: Promise<CryptoKey> | null = null;
  private constructor(readonly owner: string, private seal: CryptoKey, public state: VaultState) {}

  /** The archive key as a non-extractable key: script can use it while unlocked, but not read or copy it. */
  private static async sealingKey(raw: Bytes): Promise<CryptoKey> {
    const k = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
    raw.fill(0);
    return k;
  }

  static async create(state: VaultState, passphrase: string, fill?: (v: Vault) => Promise<void>): Promise<Vault> {
    const raw = randomBytes(32);
    const header = await wrapKey(raw, passphrase, { user_id: state.user_id, device_id: state.device_id, mode: state.mode });
    const v = new Vault(state.user_id, await Vault.sealingKey(raw), state);
    await v.wipeRows();
    await v.writeFirst();
    await fill?.(v);
    // The header goes last: until it exists this browser still counts as "not set up".
    await putSecretJson(headerName(state.user_id), header).catch((e: unknown) => { throw storageError(e); });
    return v;
  }

  static async open(user: string, passphrase: string): Promise<Vault> {
    const h = await readHeader(user);
    if (!h) throw new SecureError("no_device", "Secure messages are not set up in this browser yet.");
    if (h.user_id !== user) throw new SecureError("damaged", "This record belongs to another account.");
    const v = new Vault(user, await Vault.sealingKey(await unwrapKey(h, passphrase)), null as unknown as VaultState);
    if (!(await v.refresh())) throw new SecureError("damaged", "The secure-messages record in this browser is damaged. Restore it from a backup, or remove this device and set it up again.");
    return v;
  }

  static async changePassphrase(user: string, old: string, next: string): Promise<void> {
    await withLock(`write.${user}`, async () => {
      const h = await readHeader(user);
      if (!h) throw new SecureError("no_device", "Secure messages are not set up in this browser yet.");
      const raw = await unwrapKey(h, old);
      const fresh = await wrapKey(raw, next, { user_id: h.user_id, device_id: h.device_id, mode: h.mode });
      raw.fill(0);
      await putSecretJson(headerName(user), fresh).catch((e: unknown) => { throw storageError(e); });
    });
  }

  /** Note the device id once Agora has confirmed it (outside the seal: "Remove this device" needs it without a passphrase). */
  static async relabel(user: string, device_id: string): Promise<void> {
    const h = await readHeader(user);
    if (h && h.device_id !== device_id) await putSecretJson(headerName(user), { ...h, device_id }).catch((e: unknown) => { throw storageError(e); });
  }
  /** Delete the keys and every message of this account from this browser. */
  static async erase(user: string): Promise<void> {
    await deleteSecret(headerName(user));
    await tx(["state", "msgs", "seen", "held"], "readwrite", (s) => {
      s("state").delete(user);
      for (const n of ["msgs", "seen", "held"] as const) s(n).delete(ownerRange(user));
    });
    signal(user, Vault, "erased");
  }
  private async wipeRows(): Promise<void> {
    await tx(["state", "msgs", "seen", "held"], "readwrite", (s) => {
      s("state").delete(this.owner);
      for (const n of ["msgs", "seen", "held"] as const) s(n).delete(ownerRange(this.owner));
    });
  }

  // ---------------------------------------------------------------- sealing

  /** JSON padded to a multiple of 256 bytes, bound to its place so records cannot be swapped around. */
  private async sealed(place: string, value: unknown): Promise<Sealed> {
    const json = utf8(JSON.stringify(value));
    const padded = new Uint8Array(Math.ceil((json.length + 4) / 256) * 256);
    new DataView(padded.buffer).setUint32(0, json.length);
    padded.set(json, 4);
    const iv = randomBytes(12);
    return { iv, ct: new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: utf8(`${this.owner}|${place}`) }, this.seal, padded)) };
  }
  private async unsealed<T>(place: string, row: Sealed): Promise<T> {
    const p = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: row.iv, additionalData: utf8(`${this.owner}|${place}`) }, this.seal, row.ct));
    return JSON.parse(dec.decode(p.subarray(4, 4 + new DataView(p.buffer).getUint32(0)))) as T;
  }
  private async tag(kind: string, text: string): Promise<string> {
    this.names ??= crypto.subtle.importKey("raw", b64d(this.state.names_key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
    return b64e(new Uint8Array(await crypto.subtle.sign("HMAC", await this.names, utf8(`${kind}|${text}`))).subarray(0, 18));
  }
  /** The storage key of a message: the same sender and message id always give the same key (that is the replay check). */
  messageKey(fromUser: string, id: string): Promise<string> { return this.tag("msg", JSON.stringify([fromUser, id])); }
  private threadTag(thread: string): Promise<string> { return this.tag("thread", thread); }

  // ---------------------------------------------------------------- state

  /** Load the latest state (another tab may have changed it). False when it is gone. */
  async refresh(): Promise<boolean> {
    const row = await get<StateRow>("state", this.owner);
    if (!row) return false;
    if (row.rev === this.rev && this.state) return true;
    try {
      this.state = await this.unsealed<VaultState>("state", row);
    } catch {
      throw new SecureError("damaged", "The secure-messages record in this browser is damaged. Restore it from a backup, or remove this device and set it up again.");
    }
    this.rev = row.rev;
    return true;
  }
  private async writeFirst(): Promise<void> {
    const s = await this.sealed("state", this.state);
    await tx(["state"], "readwrite", (o) => { o("state").put({ ...s, rev: 1 }, this.owner); });
    this.rev = 1;
  }

  /** Apply a change to the latest state and store it with its messages in ONE durable transaction. `build` may run
   * again if another tab got in between, so it must only change the state it is given. */
  async commit(build: (s: VaultState) => Changes | void): Promise<void> {
    await withLock(`write.${this.owner}`, async () => {
      for (let attempt = 0; attempt < 6; attempt++) {
        if (!(await this.refresh())) throw new SecureError("locked", "Secure messages were removed from this browser in another tab.");
        const s = structuredClone(this.state);
        const ch = build(s) ?? {};
        if (!Object.values(ch).some((x) => x?.length) && JSON.stringify(s) === JSON.stringify(this.state)) return; // nothing to store
        const rows: MsgRow[] = [];
        for (const m of ch.put ?? []) {
          const id = await this.messageKey(m.from_user, m.id);
          const old = await get<MsgRow>("msgs", [this.owner, id]);
          rows.push({ owner: this.owner, id, thread: await this.threadTag(m.thread), seq: old?.seq ?? s.next_seq++,
            ...(m.expires_at ? { exp: m.expires_at } : {}), ...(await this.sealed(`msg|${id}`, m)) });
        }
        const held = await Promise.all((ch.hold ?? []).map(async (h) => ({ owner: this.owner, id: h.key, ...(await this.sealed(`held|${h.key}`, h.item)) })));
        const sealed = await this.sealed("state", s);
        const from = this.rev;
        let raced = false;
        await tx(["state", "msgs", "seen", "held"], "readwrite", (o, abort) => {
          const cur = o("state").get(this.owner) as IDBRequest<StateRow | undefined>;
          cur.onsuccess = () => {
            if (cur.result?.rev !== from) { raced = true; abort(new Error("raced")); return; }
            try {
              o("state").put({ ...sealed, rev: from + 1 }, this.owner);
              for (const r of rows) o("msgs").put(r);
              for (const k of ch.drop ?? []) o("msgs").delete([this.owner, k]);
              for (const x of ch.seen ?? []) o("seen").put({ owner: this.owner, id: x.key, at: x.at });
              for (const h of held) o("held").put(h);
              for (const k of ch.unhold ?? []) o("held").delete([this.owner, k]);
            } catch (e) { abort(storageError(e)); }
          };
        }).catch((e: unknown) => { if (!raced) throw e; });
        if (raced) continue;
        this.state = s;
        this.rev = from + 1;
        signal(this.owner, this, "changed");
        return;
      }
      throw new SecureError("storage_blocked", "Another Agora tab is busy with secure messages. Try again in a moment.");
    });
  }

  // ---------------------------------------------------------------- messages

  async hasSeen(key: string): Promise<boolean> { return (await get("seen", [this.owner, key])) !== undefined; }
  async message(key: string): Promise<Loaded | null> {
    const row = await get<MsgRow>("msgs", [this.owner, key]);
    return row ? this.load(row) : null;
  }
  private async load(row: MsgRow): Promise<Loaded | null> {
    try {
      return { ...(await this.unsealed<StoredMessage>(`msg|${row.id}`, row)), key: row.id, seq: row.seq };
    } catch {
      return null; // one damaged record never hides the rest
    }
  }
  /** A page of a conversation, oldest first: the newest `limit` messages, or those just before `before` (a seq). */
  async page(thread: string, limit: number, before?: number): Promise<{ items: Loaded[]; more: boolean }> {
    const t = await this.threadTag(thread);
    const range = IDBKeyRange.bound([this.owner, t, 0], [this.owner, t, before ?? Number.MAX_SAFE_INTEGER], false, true);
    const rows: MsgRow[] = [];
    await tx(["msgs"], "readonly", (o) => {
      const req = o("msgs").index("thread").openCursor(range, "prev");
      req.onsuccess = () => {
        const c = req.result;
        if (!c) return;
        rows.push(c.value as MsgRow);
        if (rows.length <= limit) c.continue();
      };
    });
    const more = rows.length > limit;
    const now = Date.now();
    const items = (await Promise.all(rows.slice(0, limit).map((r) => this.load(r)))).filter((m): m is Loaded => !!m && !(m.expires_at && m.expires_at <= now));
    return { items: items.reverse(), more };
  }
  async threadKeys(thread: string): Promise<string[]> {
    const t = await this.threadTag(thread);
    const r = await tx(["msgs"], "readonly", (o) => ({ req: o("msgs").index("thread").getAllKeys(IDBKeyRange.bound([this.owner, t, 0], [this.owner, t, Number.MAX_SAFE_INTEGER])) }));
    return (r.req.result as unknown as [string, string][]).map((k) => k[1]);
  }

  async heldItems(): Promise<{ key: string; item: HeldItem }[]> {
    const rows = await getAll<Sealed & { id: string }>("held", ownerRange(this.owner));
    const out = await Promise.all(rows.map(async (r) => {
      try { return { key: r.id, item: await this.unsealed<HeldItem>(`held|${r.id}`, r) }; } catch { return null; }
    }));
    return out.filter((x) => x !== null).sort((a, b) => a.item.at - b.item.at);
  }

  // ---------------------------------------------------------------- backup and import

  async exportAll(): Promise<{ messages: Loaded[]; seen: { id: string; at: number }[] }> {
    const rows = await getAll<MsgRow>("msgs", ownerRange(this.owner));
    const messages = (await Promise.all(rows.map((r) => this.load(r)))).filter((m) => m !== null).sort((a, b) => a.seq - b.seq);
    return { messages, seen: (await getAll<{ id: string; at: number }>("seen", ownerRange(this.owner))).map((s) => ({ id: s.id, at: s.at })) };
  }
}

/** Erase disappearing messages whose time is up, for every account and without any passphrase, and forget seen-marks
 * too old to matter. Safe to call at any time. Returns how many messages went. */
export async function purgeExpired(now = Date.now()): Promise<number> {
  let n = 0;
  await tx(["msgs", "seen"], "readwrite", (o) => {
    const req = o("msgs").index("exp").openCursor(IDBKeyRange.upperBound(now));
    req.onsuccess = () => { const c = req.result; if (c) { c.delete(); n++; c.continue(); } };
    const old = o("seen").index("at").openCursor(IDBKeyRange.upperBound(now - TOMBSTONE_MS));
    old.onsuccess = () => { const c = old.result; if (c) { c.delete(); c.continue(); } };
  });
  return n;
}
