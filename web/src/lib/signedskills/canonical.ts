/**
 * What a skill signature covers, byte for byte as services/agora/modules/signedskills/crypto.py builds it: a domain
 * line, then canonical JSON (keys sorted by code point, no spaces, everything outside printable ASCII as \uXXXX).
 * The browser builds these bytes itself from what it shows the member; it never signs bytes the server hands over.
 */
import { ed25519 } from "@noble/curves/ed25519.js";
import { sha256 } from "@noble/hashes/sha2.js";

export type Role = "author" | "endorse" | "agora";
export interface Statement {
  role: Role; skill_id: string; name: string; version: number; author_id: string; signer_id: string; sha256: string;
}

const enc = new TextEncoder();
const SIGNATURE_DOMAIN = "agora-skill-signature/v2\n";
const KEY_DOMAIN = "agora-skill-key/v2\n";
const REVOCATIONS_DOMAIN = "agora-skill-revocations/v2\n";

const text = (s: string) => JSON.stringify(s).replace(/[\u007f-\uffff]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);

/** Code point order (Python's), not UTF-16 unit order (JavaScript's default). */
function byCodePoint(a: string, b: string): number {
  const x = Array.from(a), y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i]!.codePointAt(0)! - y[i]!.codePointAt(0)!;
    if (d) return d;
  }
  return x.length - y.length;
}

export function canonical(v: unknown): string {
  if (v === null) return "null";
  if (typeof v === "string") return text(v);
  if (typeof v === "boolean") return String(v);
  if (typeof v === "number") {
    if (!Number.isSafeInteger(v)) throw new Error("Only whole numbers can be signed");
    return String(v === 0 ? 0 : v);
  }
  if (Array.isArray(v)) return `[${v.map(canonical).join(",")}]`;
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o).sort(byCodePoint).map((k) => `${text(k)}:${canonical(o[k])}`).join(",")}}`;
  }
  throw new Error("This value cannot be signed");
}

export const hex = (b: Uint8Array) => Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
export const b64 = (b: Uint8Array) => btoa(Array.from(b, (x) => String.fromCharCode(x)).join(""));
export const unb64 = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

export const contentHash = (content: unknown) => hex(sha256(enc.encode(canonical(content))));
/** Short name of a public key, the same on the server: 16 hex characters. */
export const keyId = (publicKeyB64: string) => hex(sha256(unb64(publicKeyB64))).slice(0, 16);
/** The key id in groups of four, easier to compare by eye. */
export const readableKeyId = (id: string) => (id.match(/.{1,4}/g) ?? []).join(" ");

export const statementMessage = (s: object) => enc.encode(SIGNATURE_DOMAIN + canonical(s));
export const keyProofMessage = (userId: string, publicKeyB64: string) => enc.encode(KEY_DOMAIN + canonical({ user_id: userId, public_key: publicKeyB64 }));
export const revocationsMessage = (list: object) => enc.encode(REVOCATIONS_DOMAIN + canonical(list));

export function verify(publicKeyB64: string, signatureB64: string, message: Uint8Array): boolean {
  try {
    return ed25519.verify(unb64(signatureB64), message, unb64(publicKeyB64), { zip215: false });
  } catch {
    return false;
  }
}
