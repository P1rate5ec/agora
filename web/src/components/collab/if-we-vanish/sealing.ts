/**
 * What happens in the browser for If We Vanish. No new cryptography: files are encrypted with lib/browserCrypto
 * (AES-256-GCM), the key is split and wrapped with the vault's recovery-share functions (lib/crypto/recovery,
 * Shamir + X25519 envelopes), and pieces are passed on with the same re-wrap a vault recovery uses.
 */
import { encryptFile } from "@/lib/browserCrypto";
import { combineShares, keyCheck, makeShareEnvelopes, readSharePayload, rewrapShare } from "@/lib/crypto/recovery";
import { b64d, b64e, randomBytes, sha256Hex, unwrapKey, wrapKey, type Envelope, type Identity } from "@/lib/vault/crypto";
import { fingerprint } from "@/lib/vault/fingerprint";
import type { ProtectionBody, ShareBody } from "@/lib/api/ifwevanish";

type Bytes = Uint8Array<ArrayBuffer>;
/** Agora keeps the encrypted copy itself up to this size (the API's request limit is 1 MiB, base64 adds a third). */
export const KEEP_MAX = 600 * 1024;
const HEAD = "agora-deposit/1 ";

export interface SealedFile { name: string; size: number; sha256: string; keyB64: string; blob: Blob }

/** Encrypt a file. Its name and type go inside the encrypted copy, so Agora does not see them. */
export async function sealFile(file: File): Promise<SealedFile> {
  const head = `${HEAD}${JSON.stringify({ name: file.name, type: file.type })}\n`;
  const out = await encryptFile(new Blob([head, file]));
  return { name: file.name, size: out.ciphertext.size, sha256: out.sha256, keyB64: out.keyB64, blob: out.ciphertext };
}

export const bytesOf = async (blob: Blob): Promise<Bytes> => new Uint8Array(await blob.arrayBuffer());

export async function blobB64(blob: Blob): Promise<string> {
  return b64e(await bytesOf(blob));
}

/** Check the encrypted copy against its fingerprint, then decrypt it. */
export async function openFile(copy: Uint8Array, key: Bytes, sha256: string): Promise<File> {
  if ((await sha256Hex(copy)) !== sha256) throw new Error("This is not the deposited copy: its fingerprint is different. Check that you have the right file.");
  const k = await crypto.subtle.importKey("raw", key, { name: "AES-GCM" }, false, ["decrypt"]);
  let plain: Bytes;
  try {
    plain = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: copy.slice(0, 12) }, k, copy.slice(12)));
  } catch {
    throw new Error("The key does not open this copy.");
  }
  const end = plain.subarray(0, 2000).indexOf(10);
  const first = end > 0 ? new TextDecoder().decode(plain.subarray(0, end)) : "";
  if (first.startsWith(HEAD)) {
    const meta = JSON.parse(first.slice(HEAD.length)) as { name?: string; type?: string };
    return new File([plain.slice(end + 1)], meta.name || "deposit", { type: meta.type || "" });
  }
  return new File([plain], "deposit");
}

/** Split a key for the release agents; any k pieces rebuild it. `mine`: also keep a copy only the uploader can open,
 * so that agents can be replaced later without uploading everything again. */
export async function splitKey(keyB64: string, agents: { user_id: string; public_key: string }[], k: number, mine?: string | null): Promise<ProtectionBody> {
  const key = b64d(keyB64);
  const ref = `iwv-${Array.from(randomBytes(16), (x) => x.toString(16).padStart(2, "0")).join("")}`;
  const made = await makeShareEnvelopes(key, ref, k, agents.map((a) => ({ id: a.user_id, publicKeyB64: a.public_key })));
  const shares = made.map((m, i) => ({ user_id: m.contact_id, envelope: m.envelope, fingerprint: fingerprint(agents[i]!.public_key) }));
  return { shares, share_ref: ref, ...(mine ? { owner_envelope: await wrapKey(key, mine) } : {}) };
}

export async function openOwnKey(envelope: Envelope, me: Identity): Promise<string> {
  try {
    return b64e(await unwrapKey(envelope, me));
  } catch {
    throw new Error("Your vault key cannot open this deposit's key any more. Upload the material again as a new version.");
  }
}

/** Release agent: my piece, wrapped again for one recipient. Refuses a piece that belongs to another deposit. */
export async function passOn(envelope: Envelope, me: Identity, shareRef: string, to: { user_id: string; public_key: string }): Promise<ShareBody> {
  let out: Envelope;
  try {
    out = await rewrapShare(envelope, me, to.public_key, shareRef);
  } catch (e) {
    if (e instanceof Error && /someone else/.test(e.message)) throw new Error("This key piece belongs to another deposit. Do not pass it on.");
    throw new Error("Your vault key cannot open your key piece. It was made for an earlier key of yours.");
  }
  return { user_id: to.user_id, envelope: out, fingerprint: fingerprint(to.public_key) };
}

/** Recipient: rebuild the key from the pieces, and check it is the right one. */
export async function rebuildKey(pieces: Envelope[], me: Identity, shareRef: string): Promise<Bytes> {
  let key: Bytes;
  let check: string;
  try {
    check = readSharePayload(await unwrapKey(pieces[0]!, me)).payload.key_check;
    key = await combineShares(pieces, me, shareRef);
  } catch {
    throw new Error("The key pieces could not be opened with this vault key. Ask the release agents to pass them on again.");
  }
  if ((await keyCheck(key)) !== check) throw new Error("The key pieces do not fit together. Ask the release agents to pass them on again.");
  return key;
}
