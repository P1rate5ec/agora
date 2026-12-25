/**
 * Vault content on this device: titles, notes and files, the sealed-value check, and proof files. Everything here works
 * on plaintext in the browser; nothing in this file talks to the server. Also used by the Grant Shelf.
 */
import type { StampRef } from "@/lib/api/vault";
import { b64d, b64e, COMMIT_LEGACY, COMMIT_V2, commitSalt, decryptBytes, decryptMeta, sha256Hex, verifyCommitment } from "./crypto";

type Bytes = Uint8Array<ArrayBuffer>;
/** Anything encrypted with an entry key: a vault entry, a share's content or a Grant Shelf part. */
export interface SealedContent {
  ciphertext: string;
  nonce: string;
  sha256: string;
  commit_alg?: string;
  encrypted_meta: { nonce: string; ct: string } | null;
}
export interface FileInfo { name: string; type: string; size: number }
export interface OpenedContent {
  title: string;
  /** Set when the content is a file rather than a note. */
  file: FileInfo | null;
  bytes: Bytes;
  salt: Bytes | null;
  /** Does the decrypted content fit the value that was time-stamped? false = it was changed after sealing. */
  matchesSeal: boolean;
}

/** Meta comes from whoever made the entry, so every field is checked before it is shown or used as a file name. */
export function readMeta(meta: Record<string, unknown>): { title: string; file: FileInfo | null; salt: Bytes | null } {
  const f = meta.file as Partial<FileInfo> | undefined;
  let salt: Bytes | null = null;
  try { salt = commitSalt(meta); } catch { /* not base64: treated as missing */ }
  return {
    title: typeof meta.title === "string" ? meta.title.slice(0, 300) : "",
    file: f && typeof f === "object" && typeof f.name === "string"
      ? { name: safeFileName(f.name), type: typeof f.type === "string" ? f.type.slice(0, 100) : "", size: typeof f.size === "number" ? f.size : 0 }
      : null,
    salt,
  };
}

/** No folders, control or direction-changing characters (they can disguise "report.exe" as a document). */
export function safeFileName(name: string): string {
  const s = Array.from(name).filter((c) => c >= " " && !/[\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069\\/:*?"<>|]/.test(c)).join("").replace(/^\.+/, "").trim();
  return s.slice(0, 120) || "file";
}

export async function openContent(c: SealedContent, key: Bytes): Promise<OpenedContent> {
  const bytes = await decryptBytes(c.ciphertext, c.nonce, key);
  const { title, file, salt } = readMeta(c.encrypted_meta ? await decryptMeta(c.encrypted_meta, key) : {});
  return { title, file, bytes, salt, matchesSeal: await verifyCommitment(c.sha256, bytes, salt, c.commit_alg ?? COMMIT_LEGACY) };
}

/** Pictures a browser can show safely as an <img>. Not SVG: it can carry script. */
const PICTURES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
export function previewKind(c: Pick<OpenedContent, "file" | "bytes">): "text" | "picture" | "none" {
  if (!c.file) return "text";
  if (PICTURES.includes(c.file.type)) return "picture";
  if (/^text\/|^application\/json$/.test(c.file.type) || /\.(txt|md|csv|tsv|json|tex|bib|py|r|jl|m)$/i.test(c.file.name)) return looksLikeText(c.bytes) ? "text" : "none";
  return "none";
}
function looksLikeText(b: Uint8Array): boolean {
  try {
    return !new TextDecoder("utf-8", { fatal: true }).decode(b).includes("\u0000");
  } catch {
    return false;
  }
}
export const asText = (b: Uint8Array): string => new TextDecoder().decode(b);

/** The short code tiled over a shared copy; the owner sees the same one beside the share, to tell copies apart. */
export const markCode = (watermarkId: string): string => watermarkId.slice(-8).toUpperCase();

export function formatSize(n: number): string {
  if (n < 1000) return `${n} bytes`;
  return n < 1_000_000 ? `${Math.round(n / 1000)} KB` : `${(n / 1_000_000).toFixed(1)} MB`;
}

/* ---------- proof files ---------- */

export interface ProofFile {
  format: "agora-vault-proof/v1";
  about: string;
  value: { alg: string; sha256: string; salt: string | null };
  seal: Record<string, unknown>;
}
const ABOUT = "To prove you had this content at that time, show this file together with the exact original content. Whoever has this "
  + "file can check a guess of the content against it, so keep it private until you want to prove something.";

/** What the server's seal says, plus the entry's secret salt: without the salt nobody can check the content later. */
export function makeProof(c: Pick<SealedContent, "sha256" | "commit_alg">, salt: Uint8Array | null, seal: Record<string, unknown>): ProofFile {
  return { format: "agora-vault-proof/v1", about: ABOUT, seal,
    value: { alg: c.commit_alg ?? COMMIT_LEGACY, sha256: c.sha256, salt: salt ? b64e(salt) : null } };
}

export interface ProofResult {
  content: boolean;
  /** The time record in the file fits the value and itself. NOT that it is true: anybody can write such a file for any date. */
  stamp: boolean;
  /** What to ask Agora's record about (`vault.checkProof`), the only thing that vouches for the date. */
  ref: StampRef | null;
}
interface SealProof { method?: string; status?: string; data?: Record<string, unknown> }

/** Check content against a proof file, here on the device: does it belong to this content, and does it fit itself? */
export async function checkProof(text: string, content: Uint8Array): Promise<ProofResult> {
  let p: ProofFile;
  try { p = JSON.parse(text) as ProofFile; } catch { throw new Error("That is not a proof file"); }
  if (p?.format !== "agora-vault-proof/v1" || typeof p.value?.sha256 !== "string" || !p.seal) throw new Error("That is not a vault proof file");
  let salt: Bytes | null = null;
  try { salt = p.value.salt ? b64d(p.value.salt) : null; } catch { /* a damaged salt cannot match */ }
  const proofs = Array.isArray(p.seal.proofs) ? (p.seal.proofs as SealProof[]) : [];
  const d = proofs.find((x) => x.method === "local_chain")?.data ?? {};
  const line = ["agora-seal-chain/v1", d.seq, d.prev_hash, d.sha256, d.seal_id, d.at].join("|");
  const stamp = d.sha256 === p.value.sha256 && d.entry_hash === (await sha256Hex(new TextEncoder().encode(line)));
  return {
    content: await verifyCommitment(p.value.sha256, content, salt, p.value.alg === COMMIT_V2 ? COMMIT_V2 : COMMIT_LEGACY),
    stamp, ref: stamp ? { seal_id: String(d.seal_id), sha256: String(d.sha256), at: String(d.at), entry_hash: String(d.entry_hash) } : null,
  };
}
