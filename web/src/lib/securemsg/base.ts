/** The light part of the protocol: the error types, base64 and canonical JSON helpers. Kept apart from protocol.ts so
 * screens that only look at stored records (device setup, before any crypto runs) do not load the crypto libraries. */
export class E2EError extends Error {}

/** Problems a member can act on. `message` is always plain language and safe to show. */
export type SecureCode =
  | "wrong_passphrase" | "weak_passphrase" | "no_device" | "damaged" | "storage_full" | "storage_blocked" | "locked"
  | "device_pending" | "device_removed" | "keys_changed" | "no_devices" | "not_reachable" | "bad_key" | "bad_backup"
  | "group_changed" | "group_too_small" | "too_long" | "empty" | "offline" | "server" | "reauth" | "recovery_wait" | "already_set_up";
export class SecureError extends Error {
  constructor(public code: SecureCode, message: string, public info: { users?: string[]; devices?: string[] } = {}) {
    super(message);
    this.name = "SecureError";
  }
}

export type Bytes = Uint8Array<ArrayBuffer>;

export function b64e(b: Uint8Array): string {
  let s = "";
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000));
  return btoa(s);
}
export function b64d(s: string): Bytes {
  if (typeof s !== "string" || !/^[A-Za-z0-9+/]*={0,2}$/.test(s) || s.length % 4 !== 0) throw new E2EError("bad base64");
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

const enc = new TextEncoder();
export function utf8(s: string): Bytes {
  return enc.encode(s) as Bytes;
}
export function hex(b: Uint8Array): string {
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}
export function randomBytes(n: number): Bytes {
  return crypto.getRandomValues(new Uint8Array(n));
}
/** 22 base64url characters from 16 random bytes: message and conversation ids. */
export function randomId(): string {
  return b64e(randomBytes(16)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
/** A name or title as one line of ordinary text: no line breaks, control characters or marks that reorder text. */
export function oneLine(s: string): string {
  return s.replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, "").replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g, " ").replace(/ {2,}/g, " ").trim();
}

/** Same bytes as Python json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False). */
export function canonicalText(v: unknown): string {
  const walk = (x: unknown): unknown => {
    if (Array.isArray(x)) return x.map(walk);
    if (x && typeof x === "object") {
      const o: Record<string, unknown> = Object.create(null) as Record<string, unknown>;
      for (const k of Object.keys(x as object).sort()) o[k] = walk((x as Record<string, unknown>)[k]);
      return o;
    }
    return x;
  };
  return JSON.stringify(walk(v));
}
export async function sha256Hex(data: Uint8Array): Promise<string> {
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", data as Bytes)));
}
