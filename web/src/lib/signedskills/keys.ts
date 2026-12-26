/**
 * The member's skill signing key (Ed25519). It is made in this browser, encrypted with a passphrase (PBKDF2-SHA256 ->
 * AES-256-GCM), and that blob is sealed once more by the device keystore (lib/keystore). The passphrase is asked for every
 * signature, so the open key exists only while one signature is made; its bytes are cleared right after.
 */
import { ed25519 } from "@noble/curves/ed25519.js";
import { deleteSecret, getSecretJson, putSecretJson } from "@/lib/keystore/keystore";
import { b64, keyProofMessage, statementMessage, unb64, type Statement } from "./canonical";

export const MIN_PASSPHRASE = 10;
const ITERATIONS = 600_000;
const enc = new TextEncoder();

export interface WrappedKey {
  format: "agora-skill-key";
  v: 1;
  kdf: "pbkdf2-sha256";
  iterations: number;
  salt: string;
  nonce: string;
  ct: string;
  public_key: string;
}

const aad = (publicKey: string) => enc.encode(`agora-skill-key/v1|${publicKey}`);
const nameFor = (userId: string) => `signedskills/key/${userId}`;

async function passKey(passphrase: string, salt: Uint8Array<ArrayBuffer>, iterations: number): Promise<CryptoKey> {
  const base = await crypto.subtle.importKey("raw", enc.encode(passphrase.normalize("NFKC")), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt, iterations }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}

/** Make a key: the encrypted key to keep, and the proof the server asks for that it is really ours. */
export async function createKey(userId: string, passphrase: string, iterations = ITERATIONS): Promise<{ key: WrappedKey; proof: string }> {
  if (passphrase.length < MIN_PASSPHRASE) throw new Error(`Use a passphrase of at least ${MIN_PASSPHRASE} characters.`);
  const secret = ed25519.utils.randomSecretKey();
  try {
    const public_key = b64(ed25519.getPublicKey(secret));
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const nonce = crypto.getRandomValues(new Uint8Array(12));
    const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: aad(public_key) },
      await passKey(passphrase, salt, iterations), new Uint8Array(secret)));
    const proof = b64(ed25519.sign(keyProofMessage(userId, public_key), secret));
    return { key: { format: "agora-skill-key", v: 1, kdf: "pbkdf2-sha256", iterations, salt: b64(salt), nonce: b64(nonce), ct: b64(ct), public_key }, proof };
  } finally {
    secret.fill(0);
  }
}

async function withSecret<T>(key: WrappedKey, passphrase: string, fn: (secret: Uint8Array) => T): Promise<T> {
  let secret: Uint8Array;
  try {
    secret = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(key.nonce), additionalData: aad(key.public_key) },
      await passKey(passphrase, unb64(key.salt), key.iterations), unb64(key.ct)));
  } catch {
    throw new Error("That passphrase does not open your signing key.");
  }
  try {
    if (b64(ed25519.getPublicKey(secret)) !== key.public_key) throw new Error("This key is damaged. Restore it from your backup.");
    return fn(secret);
  } finally {
    secret.fill(0);
  }
}

export const signStatement = (key: WrappedKey, passphrase: string, s: Statement) =>
  withSecret(key, passphrase, (secret) => b64(ed25519.sign(statementMessage(s), secret)));

/** Opens the key once: proof for registering it (again), and a check that the passphrase is right. */
export const proveKey = (key: WrappedKey, passphrase: string, userId: string) =>
  withSecret(key, passphrase, (secret) => b64(ed25519.sign(keyProofMessage(userId, key.public_key), secret)));

/** Read a backup file. Throws a plain message when it is something else. */
export function parseBackup(raw: string): WrappedKey {
  let k: Partial<WrappedKey>;
  try { k = JSON.parse(raw) as Partial<WrappedKey>; } catch { throw new Error("That file is not a signing key backup."); }
  const texts = [k?.salt, k?.nonce, k?.ct, k?.public_key].every((x) => typeof x === "string" && x);
  if (k?.format !== "agora-skill-key" || k.v !== 1 || k.kdf !== "pbkdf2-sha256" || !texts
    || !Number.isInteger(k.iterations) || k.iterations! < 1 || k.iterations! > 5_000_000) throw new Error("That file is not a signing key backup.");
  const { format, v, kdf, iterations, salt, nonce, ct, public_key } = k as WrappedKey;
  return { format, v, kdf, iterations, salt, nonce, ct, public_key };
}

export const saveKey = (userId: string, key: WrappedKey) => putSecretJson(nameFor(userId), key);
export const loadKey = (userId: string) => getSecretJson<WrappedKey>(nameFor(userId));
export const forgetKey = (userId: string) => deleteSecret(nameFor(userId));
