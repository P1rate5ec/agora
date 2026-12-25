/**
 * The first version kept everything in one passphrase-locked record in localStorage (PBKDF2, AES-GCM). This reads such
 * a record once, moves its keys and messages into the sealed archive (vault.ts, Argon2id) and then deletes it.
 */
import type { SecureApi, Suite } from "@/lib/api/securemsg";
import { SecureError, b64d, b64e, randomBytes, utf8 } from "./base";
import type { BackupData } from "./backup";
import { freshState, newKeys, restoreDevice, type Restored } from "./enroll";
import { importKey } from "./pgp";
import type { DeviceState } from "./protocol";
import { contactOf } from "./trust";
import type { StoredMessage } from "./types";

export interface KeyValueStore { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem(key: string): void }
interface OldBlob { v: 1; iterations: number; salt: string; nonce: string; ct: string; user_id: string; device_id: string; mode: string }
interface OldMessage { id: string; conv: string; from_user: string; body: string; sent: number; outgoing: boolean; expires_at: string | null }
interface OldData {
  mode: Suite; user_id: string; device_id: string; pgp?: { privateKey: string; publicKey: string }; pq?: DeviceState; messages: OldMessage[];
  conversations: Record<string, { conv: string; participants: string[]; updated: number }>; verified: Record<string, string>;
}
const AAD = utf8("agora-securemsg/local-v1");
const KEY = (user: string) => `agora.securemsg.device.${user}`;

function browserStore(): KeyValueStore | null {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}
export function oldRecord(userId: string, store = browserStore()): OldBlob | null {
  try {
    const b = JSON.parse(store?.getItem(KEY(userId)) ?? "null") as OldBlob | null;
    return b?.v === 1 && Number.isInteger(b.iterations) && b.iterations > 0 && b.iterations <= 5_000_000 ? b : null;
  } catch {
    return null;
  }
}
export function forgetOldRecord(userId: string, store = browserStore()): void { store?.removeItem(KEY(userId)); }

async function oldKey(passphrase: string, salt: string, iterations: number, use: KeyUsage): Promise<CryptoKey> {
  const base = await crypto.subtle.importKey("raw", utf8(passphrase), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: b64d(salt), iterations }, base, { name: "AES-GCM", length: 256 }, false, [use]);
}
/** Tests only: write a record the way the first version did. */
export async function writeOldRecord(data: OldData, passphrase: string, iterations: number, store: KeyValueStore): Promise<void> {
  const salt = b64e(randomBytes(16));
  const nonce = randomBytes(12);
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: AAD }, await oldKey(passphrase, salt, iterations, "encrypt"), utf8(JSON.stringify(data)));
  store.setItem(KEY(data.user_id), JSON.stringify({ v: 1, kdf: "pbkdf2-sha256", iterations, salt, nonce: b64e(nonce), ct: b64e(new Uint8Array(ct)),
    user_id: data.user_id, device_id: data.device_id, mode: data.mode }));
}

export async function moveOldRecord(api: SecureApi, userId: string, passphrase: string, store = browserStore()): Promise<Restored> {
  const blob = oldRecord(userId, store);
  if (!blob) throw new SecureError("no_device", "Secure messages are not set up in this browser yet.");
  let old: OldData;
  try {
    const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64d(blob.nonce), additionalData: AAD }, await oldKey(passphrase, blob.salt, blob.iterations, "decrypt"), b64d(blob.ct));
    old = JSON.parse(new TextDecoder().decode(pt)) as OldData;
  } catch {
    throw new SecureError("wrong_passphrase", "That passphrase is not right. Nothing was changed.");
  }
  const own = old.pgp ? await importKey(old.pgp.privateKey, passphrase) : undefined;
  const keys = await newKeys(old.mode, userId, own, old.pq);
  const state = freshState(userId, keys, { device_id: old.device_id, state: "active" });
  const messages: StoredMessage[] = [];
  for (const c of Object.values(old.conversations)) {
    if (c.participants.length !== 1) continue; // old groups had no agreed member list: they start anew
    const thread = `d:${c.participants[0]}`;
    state.convs[c.conv] = thread;
    state.conversations[thread] ??= { thread, conv: c.conv, kind: "direct", members: c.participants, title: null, updated: c.updated, unread: 0, preview: null, ttl: 0 };
    for (const m of old.messages.filter((x) => x.conv === c.conv && Number.isSafeInteger(x.sent)).sort((a, b) => a.sent - b.sent)) {
      messages.push({ id: m.id, thread, kind: "msg", from_user: m.from_user, body: m.body, sent: m.sent, received: m.sent, outgoing: m.outgoing,
        expires_at: m.expires_at ? Date.parse(m.expires_at) || null : null, ...(m.outgoing ? { status: "sent" as const } : {}) });
    }
  }
  // Someone compared before: the old number cannot be checked against single keys, so ask to compare once more.
  for (const u of Object.keys(old.verified ?? {})) contactOf(state, u).verified = { fprs: [], at: 0 };
  const data: BackupData = { user_id: userId, made: Date.now(), state, messages, seen: [] };
  const out = await restoreDevice({ api, userId, data, passphrase });
  forgetOldRecord(userId, store);
  return out;
}
