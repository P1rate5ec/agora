/**
 * OpenPGP for Agora secure messages, all through openpgp.js: making a key, making a nameless copy of a key the member
 * brings, checking keys, proofs, and signing-then-encrypting one binary message (envelope.ts) to pinned keys.
 *
 * Defaults: RFC 9580 v6 keys on Curve25519, AEAD (OCB) where every recipient supports it, no compression.
 * openpgp.js is loaded on first use: it is large, and it cannot load inside jsdom (tests use a node environment).
 */
import type * as OpenPGP from "openpgp";
import { E2EError, SecureError, utf8, type Bytes } from "./base";
import { MAX_FUTURE } from "./envelope";

export const NEUTRAL_ID = "Agora member";
const MIN_DAYS_LEFT = 7;
const DAY = 86_400_000;

type Lib = typeof OpenPGP;
const load = (): Promise<Lib> => import("openpgp");
let loader = load;
/** Tests only: what happens when that part of the app does not arrive. */
export function setPgpLoaderForTests(f: (() => Promise<Lib>) | null): void { loader = f ?? load; }
async function lib(): Promise<{ o: Lib; config: Partial<OpenPGP.Config> }> {
  // "offline" is never taken for a bad key or a bad message: callers pass it on and nothing is deleted.
  const o = await loader().catch(() => { throw new SecureError("offline", "A part of Agora did not load. Check your connection and reload the page."); });
  return { o, config: { v6Keys: true, aeadProtect: true, preferredAEADAlgorithm: o.enums.aead.ocb,
    preferredCompressionAlgorithm: o.enums.compression.uncompressed, maxDecompressedMessageSize: 300_000, showVersion: false, showComment: false } };
}

export interface MadeKey { privateKey: string; publicKey: string; fpr: string }
const fprOf = (k: { getFingerprint(): string }) => k.getFingerprint().toUpperCase();
const bad = (m: string) => new SecureError("bad_key", m);

async function finish(key: OpenPGP.PrivateKey): Promise<MadeKey> {
  const publicKey = key.toPublic().armor();
  if (publicKey.includes("PRIVATE KEY")) throw new Error("refusing to publish a private key");
  await checkPublicKey(publicKey, true);
  return { privateKey: key.armor(), publicKey, fpr: fprOf(key) };
}

export async function makeKey(): Promise<MadeKey> {
  const { o, config } = await lib();
  const { privateKey } = await o.generateKey({ type: "curve25519", userIDs: [{ name: NEUTRAL_ID }], format: "object", config });
  return finish(privateKey);
}

function weakness(k: { getAlgorithmInfo(): { algorithm: string; bits?: number; curve?: string } }): string | null {
  const a = k.getAlgorithmInfo();
  if (/^rsa/i.test(a.algorithm)) return (a.bits ?? 0) >= 3072 ? null : `It is an RSA key of ${a.bits ?? "unknown"} bits; at least 3072 are needed.`;
  if (/^(ed25519|ed448|x25519|x448|eddsa|eddsaLegacy)$/i.test(a.algorithm)) return null;
  if (/^(ecdsa|ecdh)$/i.test(a.algorithm)) return /^(nistP256|nistP384|nistP521|curve25519|curve25519Legacy|ed25519|ed25519Legacy)$/i.test(a.curve ?? "") ? null : `It uses a curve Agora does not accept (${a.curve ?? "unknown"}).`;
  return "It uses an old or unknown type of encryption.";
}

export interface KeyFacts { fpr: string; expires: number | null; userIDs: string[]; algorithm: string }
/** Can this public key be used right now (types, strength, dates, not revoked)? Throws a plain explanation if not.
 * `nameless` also insists that it says nothing about who owns it (what Agora is allowed to receive from us). */
export async function checkPublicKey(armored: string, nameless = false): Promise<KeyFacts> {
  const { o, config } = await lib();
  let key: OpenPGP.PublicKey;
  try {
    key = await o.readKey({ armoredKey: armored, config });
  } catch {
    throw bad("This is not a readable OpenPGP key.");
  }
  if (key.isPrivate()) throw bad("This contains a private key.");
  const when = new Date(Date.now() + MAX_FUTURE); // the other person's clock may run a little ahead
  if (await key.isRevoked(undefined, undefined, when)) throw bad("This key has been revoked.");
  const end = await key.getExpirationTime().catch(() => null);
  if (end === null) throw bad("This key is not valid.");
  if (end !== Infinity && (end as Date).getTime() <= Date.now()) throw bad("This key has expired.");
  let enc: OpenPGP.Key | OpenPGP.Subkey;
  try {
    enc = await key.getEncryptionKey(undefined, when);
    await key.getSigningKey(undefined, when);
  } catch {
    throw bad("This key cannot both sign and receive encrypted messages.");
  }
  const weak = weakness(key) ?? weakness(enc);
  if (weak) throw bad(`This key is not strong enough. ${weak}`);
  const userIDs = key.getUserIDs();
  if (nameless) {
    const others = key.users.some((u) => u.otherCertifications.length || u.userAttribute);
    if (userIDs.some((u) => u !== NEUTRAL_ID) || others) throw bad("This key still says who you are, so it was not sent.");
  }
  const a = key.getAlgorithmInfo();
  return { fpr: fprOf(key), expires: end === Infinity ? null : (end as Date).getTime(), userIDs, algorithm: `${a.algorithm}${a.bits ? ` ${a.bits}` : ""}` };
}

export interface ImportPreview extends MadeKey { removed: string[]; expires: number | null; algorithm: string }
/** A copy of the member's own key that no longer says who they are: same fingerprint, only the neutral name, no
 * signatures by other people, and only the parts that are still valid. The original names never leave this browser. */
export async function importKey(armoredPrivate: string, passphrase: string): Promise<ImportPreview> {
  const { o, config } = await lib();
  const text = armoredPrivate.trim();
  if (text.includes("PUBLIC KEY BLOCK") && !text.includes("PRIVATE KEY BLOCK")) throw bad("That is a public key. To use your own key here, paste the private key block.");
  let key: OpenPGP.PrivateKey;
  try {
    key = await o.readPrivateKey({ armoredKey: text, config });
  } catch {
    throw bad("This is not a readable OpenPGP private key. Paste the whole block, from BEGIN to END.");
  }
  if ((key.keyPacket as unknown as { isDummy(): boolean }).isDummy()) throw bad("The main part of this key is missing (it is kept offline or on a card), so a nameless copy cannot be made. Make a new key here instead.");
  if (await key.isRevoked()) throw bad("This key has been revoked, so it cannot be used.");
  const end = await key.getExpirationTime().catch(() => null);
  if (end === null) throw bad("This key is not valid.");
  if (end !== Infinity && (end as Date).getTime() <= Date.now()) throw bad("This key has expired. Give it a new end date in your OpenPGP program first.");
  if (end !== Infinity && (end as Date).getTime() <= Date.now() + MIN_DAYS_LEFT * DAY) throw bad(`This key ends within ${MIN_DAYS_LEFT} days. Give it a new end date in your OpenPGP program first.`);
  // Leave out parts that were cancelled or are over: a fresh copy must not bring them back to life.
  const keep: OpenPGP.Subkey[] = [];
  for (const s of key.subkeys) {
    const subEnd = await s.getExpirationTime().catch(() => null);
    const valid = await s.verify().then(() => true, () => false);
    if (valid && subEnd !== null && (subEnd === Infinity || (subEnd as Date).getTime() > Date.now() + MIN_DAYS_LEFT * DAY)) keep.push(s);
  }
  key.subkeys = keep;
  if (!key.isDecrypted()) {
    try {
      key = await o.decryptKey({ privateKey: key, passphrase, config });
    } catch {
      throw new SecureError("wrong_passphrase", "That is not this key's current passphrase.");
    }
  }
  const before = key.getUserIDs().filter((u) => u !== NEUTRAL_ID);
  const created = key.getCreationTime().getTime();
  const seconds = end === Infinity ? 0 : Math.floor(((end as Date).getTime() - created) / 1000);
  const { privateKey } = await o.reformatKey({ privateKey: key, userIDs: [{ name: NEUTRAL_ID }], keyExpirationTime: seconds, format: "object", config });
  const made = await finish(privateKey);
  const facts = await checkPublicKey(made.publicKey, true);
  if (made.fpr !== fprOf(key)) throw bad("The copy of this key does not match the original.");
  return { ...made, removed: before, expires: facts.expires, algorithm: facts.algorithm };
}

/** The private key on its own, locked with a passphrase, for another OpenPGP program. */
export async function exportPrivate(privateKey: string, passphrase: string): Promise<string> {
  const { o, config } = await lib();
  const key = await o.readPrivateKey({ armoredKey: privateKey });
  return (await o.encryptKey({ privateKey: key, passphrase, config: { ...config, s2kIterationCountByte: 255 } })).armor();
}

export async function fingerprintOf(armoredPublic: string): Promise<string> {
  const { o } = await lib();
  return fprOf(await o.readKey({ armoredKey: armoredPublic }));
}

/** A detached signature over a statement this client wrote itself (never text supplied by the server). */
export async function signStatement(statement: string, privateKey: string): Promise<string> {
  const { o, config } = await lib();
  return (await o.sign({ message: await o.createMessage({ binary: utf8(statement) }), signingKeys: await o.readPrivateKey({ armoredKey: privateKey }),
    detached: true, format: "armored", config })) as string;
}
export async function checkStatement(statement: string, signature: string, publicKey: string): Promise<boolean> {
  const { o, config } = await lib();
  try {
    const r = await o.verify({ message: await o.createMessage({ binary: utf8(statement) }), signature: await o.readSignature({ armoredSignature: signature }),
      verificationKeys: await o.readKey({ armoredKey: publicKey }), date: new Date(Date.now() + MAX_FUTURE), config });
    if (r.signatures.length !== 1) return false;
    return (await r.signatures[0]!.verified) === true;
  } catch {
    return false;
  }
}

/** The newest date inside a key: encryption must not use an earlier one, or a key made on a fast clock looks unborn. */
function newest(k: OpenPGP.PublicKey): number {
  const sigs = [...((k as unknown as { directSignatures?: OpenPGP.SignaturePacket[] }).directSignatures ?? []), ...k.users.flatMap((u) => u.selfCertifications), ...k.subkeys.flatMap((s) => s.bindingSignatures)];
  return Math.max(k.getCreationTime().getTime(), ...sigs.map((s) => s.created?.getTime() ?? 0));
}

/** Sign with this device's key, then encrypt to exactly the given public keys. */
export async function sealTo(data: Bytes, publicKeys: string[], privateKey: string): Promise<string> {
  const { o, config } = await lib();
  const encryptionKeys = await Promise.all(publicKeys.map((k) => o.readKey({ armoredKey: k })));
  const now = Date.now();
  const date = new Date(Math.min(now + MAX_FUTURE, Math.max(now, ...encryptionKeys.map(newest))));
  return (await o.encrypt({ message: await o.createMessage({ binary: data }), encryptionKeys, signingKeys: await o.readPrivateKey({ armoredKey: privateKey }),
    format: "armored", date, config })) as string;
}

/** Open a message and require exactly one signature, valid by exactly this pinned key. Anything else shows nothing.
 * The key must have been valid when it signed. Whether that time is plausible is decided from the signed `sent` time
 * (envelope.ts `checkReceived`), so a clock that is off is told apart from a forgery. */
export async function openFrom(armored: string, senderKey: string, privateKey: string): Promise<Uint8Array> {
  const { o, config } = await lib();
  let r: OpenPGP.DecryptMessageResult & { data: unknown };
  try {
    r = (await o.decrypt({ message: await o.readMessage({ armoredMessage: armored, config }), decryptionKeys: await o.readPrivateKey({ armoredKey: privateKey }),
      verificationKeys: await o.readKey({ armoredKey: senderKey }), format: "binary", date: null as unknown as Date, config })) as typeof r;
  } catch {
    throw new E2EError("cannot decrypt");
  }
  if (r.signatures.length !== 1) throw new E2EError("bad signature");
  const ok = await r.signatures[0]!.verified.catch(() => false);
  if (ok !== true || !(r.data instanceof Uint8Array)) throw new E2EError("bad signature");
  return r.data;
}
