/**
 * Seal proof files, made and checked in the browser. Mirrors services/agora/modules/seal/verify.py: the file is hashed
 * here, the chain entry is recomputed here and Agora's signature is checked here. Nothing is uploaded.
 */
import { ed25519 } from "@noble/curves/ed25519.js";
import { hmac } from "@noble/hashes/hmac.js";
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex, concatBytes, hexToBytes, utf8ToBytes } from "@noble/hashes/utils.js";

export const PLAIN = "sha256";
export const BLINDED = "hmac-sha256-salted/v1";
const HEX64 = /^[0-9a-f]{64}$/;

export interface ProofFile {
  format: string; seal_id: string; sha256: string; sealed_at: string; sandbox?: boolean; statement?: string;
  blinding?: { commit_alg: string; salt: string | null };
  proofs: { method: string; status: string; data: Record<string, unknown> }[];
  signature: { public_key: string; signature: string } | null;
}

/** A fresh secret code (32 random bytes, hex). Without it nobody can test guesses against a blinded seal. */
export function newCode(): string {
  return bytesToHex(crypto.getRandomValues(new Uint8Array(32)));
}

/** The value that is sealed for a file fingerprint and a secret code. */
export function blind(fileSha256: string, code: string): string {
  return bytesToHex(hmac(sha256, hexToBytes(code), concatBytes(utf8ToBytes("agora-seal/v2|commit|"), hexToBytes(fileSha256))));
}

export function textSha256(text: string): string {
  return bytesToHex(sha256(utf8ToBytes(text)));
}

const isProof = (p: unknown): p is ProofFile => {
  const x = p as Partial<ProofFile> | null;
  return !!x && typeof x === "object" && x.format === "agora-seal-proof/v1" && HEX64.test(String(x.sha256)) && Array.isArray(x.proofs);
};

/** The proofs in a downloaded file: a seal's proof, a record with the proofs of all its versions, or a timeline. Throws a sentence a member can act on. */
export function readProofs(text: string): ProofFile[] {
  let raw: unknown;
  try { raw = JSON.parse(text); } catch { throw new Error("This is not a proof file. Choose the .json file you downloaded from Agora."); }
  const x = (raw && typeof raw === "object" ? raw : {}) as { proof?: unknown; earlier_proofs?: unknown; proofs?: unknown };
  const earlier = Array.isArray(x.earlier_proofs) ? x.earlier_proofs.map((e: { proof?: unknown } | null) => e?.proof) : [];
  const many = x.proofs && !Array.isArray(x.proofs) && typeof x.proofs === "object" ? Object.values(x.proofs) : [];
  const found = [raw, x.proof, ...earlier, ...many].filter(isProof);
  if (!found.length) throw new Error("This file is not an Agora proof, or it is damaged.");
  return found;
}

export type CheckState = "ok" | "bad" | "unknown";
export interface ProofCheck { id: "file" | "entry" | "signature" | "outside"; state: CheckState; text: string }
export interface ProofResult { verdict: CheckState; checks: ProofCheck[]; sealedAt: string }

const same = (a: unknown, b: unknown) => typeof a === "string" && typeof b === "string" && a.toLowerCase() === b.toLowerCase();

function fileCheck(p: ProofFile, fileSha256: string | null, code: string): ProofCheck {
  const id = "file" as const;
  if (!fileSha256) return { id, state: "unknown", text: "No file chosen, so nothing was compared with the proof." };
  if ((p.blinding?.commit_alg ?? PLAIN) === PLAIN) {
    return same(fileSha256, p.sha256) ? { id, state: "ok", text: "This is exactly the file that was sealed." }
      : { id, state: "bad", text: "This is not the file that was sealed. Even one changed character makes a different file." };
  }
  if (p.blinding?.commit_alg !== BLINDED) return { id, state: "unknown", text: "This proof uses a method this page does not know." };
  const salt = (p.blinding.salt || code).trim().toLowerCase();
  if (!HEX64.test(salt)) return { id, state: "unknown", text: "This seal is private: the owner's secret code is needed to compare a file with it." };
  return same(blind(fileSha256, salt), p.sha256) ? { id, state: "ok", text: "This is exactly the file that was sealed." }
    : { id, state: "bad", text: "The file or the secret code does not match the seal." };
}

function entryHash(p: ProofFile): { hash: string; seq: unknown } | null {
  const d = p.proofs.find((x) => x?.method === "local_chain")?.data;
  if (!d || !same(d.sha256, p.sha256)) return null;
  const hash = textSha256(`agora-seal-chain/v1|${d.seq}|${d.prev_hash}|${d.sha256}|${d.seal_id}|${d.at}`);
  return same(hash, d.entry_hash) && d.at === p.sealed_at ? { hash, seq: d.seq } : null;
}

function signatureCheck(p: ProofFile, entry: string | null, keys: string[] | null): ProofCheck {
  const id = "signature" as const;
  if (!p.signature) return { id, state: "unknown", text: "The file carries no signature from Agora." };
  let good = false;
  try {
    good = entry !== null && ed25519.verify(hexToBytes(p.signature.signature), utf8ToBytes(`agora-seal-signature/v1|${entry}`), hexToBytes(p.signature.public_key));
  } catch { good = false; }
  if (!good) return { id, state: "bad", text: "The signature is not valid, so this file was changed or did not come from Agora." };
  if (keys === null) return { id, state: "unknown", text: "The signature fits the key inside the file, but Agora's published keys could not be loaded to compare." };
  return keys.some((k) => same(k, p.signature!.public_key)) ? { id, state: "ok", text: "Signed by Agora." }
    : { id, state: "bad", text: "The file is signed with a key that is not Agora's." };
}

function outsideCheck(p: ProofFile): ProofCheck {
  const id = "outside" as const;
  const ext = p.proofs.filter((x) => x && x.method !== "local_chain");
  if (p.sandbox || ext.some((x) => (x.data as { sandbox?: boolean } | undefined)?.sandbox))
    return { id, state: "unknown", text: "The outside timestamp in this file is a test and proves nothing." };
  if (ext.some((x) => x.status === "complete"))
    return { id, state: "unknown", text: "An outside timestamp is included. This page does not check it; an expert can, with the instructions in the file." };
  return { id, state: "unknown", text: ext.length ? "An outside timestamp was asked for and is not finished yet." : "No outside timestamp: the time rests on Agora's own log." };
}

/** Everything is computed here. `keys` are Agora's published keys, null when they could not be loaded (offline). */
export function checkProof(p: ProofFile, fileSha256: string | null, keys: string[] | null, code = ""): ProofResult {
  const entry = entryHash(p);
  const checks: ProofCheck[] = [
    fileCheck(p, fileSha256, code),
    entry ? { id: "entry", state: "ok", text: "The time and the seal fit together; neither was changed." }
      : { id: "entry", state: "bad", text: "The time or the seal in this file was changed." },
    signatureCheck(p, entry?.hash ?? null, keys),
    outsideCheck(p),
  ];
  const main = checks.filter((c) => c.id !== "outside");
  const verdict: CheckState = main.some((c) => c.state === "bad") ? "bad" : main.every((c) => c.state === "ok") ? "ok" : "unknown";
  return { verdict, checks, sealedAt: p.sealed_at };
}

/** Checks against each proof in a file and returns the one that fits; the first one when none does. */
export function checkProofs(list: ProofFile[], fileSha256: string | null, keys: string[] | null, code = ""): ProofResult {
  const all = list.map((p) => checkProof(p, fileSha256, keys, code));
  return all.find((r) => r.checks[0]!.state === "ok") ?? all[0]!;
}
