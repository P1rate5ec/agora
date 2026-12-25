/**
 * Passphrase to key: Argon2id (RFC 9106) from @noble/hashes, so a copied device store or backup file is slow to guess.
 * 64 MiB, 3 passes, 1 lane (RFC 9106's second recommended option uses 4 lanes, which plain JavaScript cannot run in
 * parallel). The parameters are stored with each record, so they can be raised later without breaking old records.
 */
import { argon2idAsync } from "@noble/hashes/argon2.js";
import { SecureError, b64d, b64e, randomBytes, utf8, type Bytes } from "./base";

export const MIN_PASSPHRASE = 12;
export interface KdfParams { name: "argon2id"; m: number; t: number; p: number; salt: string }
export const KDF_COST = { m: 65536, t: 3, p: 1 };
/** Limits on parameters read from a file: a crafted backup must not freeze the browser or ask for no work at all. */
const MAX = { m: 262144, t: 10, p: 4 };

let cost = KDF_COST;
/** Tests only: cheaper parameters, because the real ones take about a second each. */
export function setKdfCostForTests(c: { m: number; t: number; p: number } | null): void {
  cost = c ?? KDF_COST;
}
export function newKdf(): KdfParams {
  return { name: "argon2id", ...cost, salt: b64e(randomBytes(16)) };
}
export function kdfOk(k: unknown): k is KdfParams {
  const o = k as KdfParams | null;
  return !!o && o.name === "argon2id" && Number.isInteger(o.m) && Number.isInteger(o.t) && Number.isInteger(o.p)
    && o.m >= 8 && o.m <= MAX.m && o.t >= 1 && o.t <= MAX.t && o.p >= 1 && o.p <= MAX.p
    && typeof o.salt === "string" && /^[A-Za-z0-9+/]{22,88}={0,2}$/.test(o.salt);
}

/** The passphrase as typed on any keyboard gives the same key (accents compose the same way everywhere). */
export async function passphraseKey(passphrase: string, k: KdfParams): Promise<CryptoKey> {
  if (!kdfOk(k)) throw new SecureError("damaged", "This file or device record is damaged.");
  const raw = await argon2idAsync(utf8(passphrase.normalize("NFC")), b64d(k.salt), { m: k.m, t: k.t, p: k.p, dkLen: 32, asyncTick: 20 });
  try {
    return await crypto.subtle.importKey("raw", raw as Bytes, "AES-GCM", false, ["encrypt", "decrypt"]);
  } finally {
    raw.fill(0);
  }
}

const COMMON = /^(password|passphrase|letmein|qwerty|iloveyou|welcome|dragon|monkey|agora|abc|123)/i;
export type Strength = "short" | "weak" | "fair" | "strong";
/** A rough guide for the meter, not a guarantee: length, distinct words, and variety. */
export function strengthOf(p: string): Strength {
  if (p.length < MIN_PASSPHRASE) return "short";
  const distinct = new Set(p.toLowerCase()).size;
  const words = new Set(p.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((w) => w.length > 2)).size;
  if (distinct < 6 || /^(.{1,4})\1+.{0,3}$/.test(p) || (COMMON.test(p) && p.length < 24)) return "weak";
  const classes = [/\p{Ll}/u, /\p{Lu}/u, /\p{N}/u, /[^\p{L}\p{N}]/u].filter((r) => r.test(p)).length;
  if (words >= 5 || p.length >= 24 || (p.length >= 18 && classes >= 3)) return "strong";
  return words >= 3 || classes >= 3 || p.length >= 18 ? "fair" : "weak";
}

/** Six groups of four from an alphabet without look-alikes: about 118 random bits, readable enough to write down. */
export function suggestPassphrase(): string {
  const abc = "abcdefghjkmnpqrstuvwxyz23456789"; // 31 letters
  const out: string[] = [];
  while (out.length < 24) for (const x of randomBytes(32)) if (x < 248 && out.length < 24) out.push(abc[x % 31]!);
  return out.join("").replace(/(.{4})(?=.)/g, "$1-");
}
