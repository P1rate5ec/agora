/**
 * What the browser does to a prediction, protocol or result before it is sent (services/agora/modules/blindvalidation).
 *
 * Package: one JSON object holding the text and an optional file, a random salt, and padding up to a fixed size, so
 * neither the size nor the hash of what is stored says anything about the contents.
 * Team custody: the package is encrypted here with a fresh AES-256-GCM key. The server gets the ciphertext (12-byte
 * IV first) and a salted commitment (the vault's); the opening key is base64(key || salt) and stays on this device,
 * sealed in the keystore, plus in the backup file the team downloads.
 */
import { b64d, b64e, commitment, randomBytes, sha256Hex } from "@/lib/vault/crypto";
import { getSecretJson, putSecretJson } from "@/lib/keystore/keystore";
import type { SealedPrediction } from "@/lib/api/blindvalidation";

export const MAX_FILE = 480_000;
export const MAX_TEXT = 20_000;
/** Sizes a package is padded to. */
export const SIZES = [4_096, 16_384, 65_536, 262_144, 720_000];
const AAD = new TextEncoder().encode("agora-blindvalidation/v1|prediction");
const KEY_KIND = "agora-blind-validation-key/v1";

export interface PackedFile { name: string; type: string; b64: string }
export interface Package { text: string; file: PackedFile | null }

export async function readFileForPackage(file: File): Promise<PackedFile> {
  if (file.size > MAX_FILE) throw new Error("This file is larger than 480 kB. Add a smaller one, or put a link to it in the text.");
  return { name: file.name.slice(0, 200), type: file.type.slice(0, 100), b64: b64e(new Uint8Array(await file.arrayBuffer())) };
}

/** The bytes to seal: padded and salted, always one of a few sizes. */
export function pack(p: Package): Uint8Array<ArrayBuffer> {
  const enc = new TextEncoder();
  const head = { v: 1, text: p.text, file: p.file, salt: b64e(randomBytes(16)), pad: "" };
  const bare = enc.encode(JSON.stringify(head)).length;
  const size = SIZES.find((s) => s >= bare);
  if (!size) throw new Error("The text and the file are too large together. Shorten the text or pick a smaller file.");
  return enc.encode(JSON.stringify({ ...head, pad: "0".repeat(size - bare) }));
}

/** Read a package back. Contents that are not a package (sent by another program) come back as text or as a file. */
export function unpack(bytes: Uint8Array): Package {
  let raw: string;
  try {
    raw = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return { text: "", file: { name: "contents.bin", type: "", b64: b64e(bytes) } };
  }
  try {
    const o = JSON.parse(raw) as { v?: unknown; text?: unknown; file?: Partial<PackedFile> | null };
    if (o && o.v === 1 && typeof o.text === "string") {
      const f = o.file;
      const ok = f && typeof f.name === "string" && typeof f.b64 === "string";
      return { text: o.text, file: ok ? { name: f.name!, type: typeof f.type === "string" ? f.type : "", b64: f.b64! } : null };
    }
  } catch { /* plain text */ }
  return { text: raw, file: null };
}
export const unpackB64 = (b64: string): Package => unpack(b64d(b64));
export const hashB64 = (b64: string): Promise<string> => sha256Hex(b64d(b64));

/** A file from the other side, always offered as a plain download: its declared type is never trusted. */
export function fileBlob(f: PackedFile): { blob: Blob; name: string } {
  const name = f.name.replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069/\\:*?"<>|]/g, "_").replace(/^\.+/, "").slice(-120) || "file";
  return { blob: new Blob([b64d(f.b64)], { type: "application/octet-stream" }), name };
}

/** Encrypt a prediction so that only the holder of the opening key can read it. */
export async function sealForTeam(plain: Uint8Array): Promise<{ body: SealedPrediction; openingKey: string }> {
  const raw = randomBytes(32), salt = randomBytes(32), iv = randomBytes(12);
  const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt"]);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: AAD }, key, new Uint8Array(plain)));
  const out = new Uint8Array(12 + ct.length);
  out.set(iv); out.set(ct, 12);
  const both = new Uint8Array(64);
  both.set(raw); both.set(salt, 32);
  return { body: { payload_b64: b64e(out), custody: "team", commitment: await commitment(plain, salt) }, openingKey: b64e(both) };
}

// ---- the opening key on this device -------------------------------------------------------------------------------
const slot = (studyId: string) => `blindvalidation:${studyId}`;

/** Newest first. An earlier key is kept: if sending the new prediction failed, the older one is still the sealed one. */
export async function savedKeys(studyId: string): Promise<string[]> {
  try {
    return (await getSecretJson<{ keys: string[] }>(slot(studyId)))?.keys ?? [];
  } catch {
    return [];
  }
}
export async function saveKey(studyId: string, key: string): Promise<void> {
  const before = await savedKeys(studyId);
  await putSecretJson(slot(studyId), { keys: [key, ...before.filter((k) => k !== key)].slice(0, 5) });
}

export function keyFile(study: { id: string; title: string }, key: string): Blob {
  const about = "This file opens your sealed prediction on Agora. Keep it private and keep it safe: Agora has no copy.";
  return new Blob([JSON.stringify({ kind: KEY_KIND, about, study_id: study.id, study: study.title, key }, null, 2)], { type: "application/json" });
}
export const isKey = (k: string): boolean => {
  try { return b64d(k).length === 64; } catch { return false; }
};
/** The key in a backup file, checked against the study it belongs to. */
export function readKeyFile(text: string, studyId: string): string {
  let o: { kind?: unknown; study_id?: unknown; study?: unknown; key?: unknown };
  try { o = JSON.parse(text); } catch { throw new Error("This is not an Agora key file."); }
  if (!o || o.kind !== KEY_KIND || typeof o.key !== "string" || !isKey(o.key)) throw new Error("This is not an Agora key file.");
  if (o.study_id !== studyId) throw new Error(typeof o.study === "string" ? `This key file belongs to another study: ${o.study}` : "This key file belongs to another study.");
  return o.key;
}
