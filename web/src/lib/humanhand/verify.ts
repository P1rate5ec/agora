// Checks an exported Human Hand Record on the member's device (same rules as modules/humanhand/verify.py). Only the
// fingerprint and Agora's signature are then sent to the server; the record itself never leaves the device.
export interface SealedContribution {
  n: number; person: number; category_label: string; happened_at: string; confirmed_at: string | null;
  commitment: string; evidence: { type: string; commitment: string }[];
}
export interface SealedBody {
  record_id: string; version: number; title: string; sealed_at: string;
  contributions: SealedContribution[];
  ai_involvement: { agent_or_model: string; tasks: string[] }[];
}
export interface Opening { salt: string; name: string; summary: string; evidence?: ({ label: string; sha256: string | null } | null)[] }
export interface LocalCheck {
  ok: boolean;
  problems: string[];
  /** Details the person who exported the file could not include (private links, erased accounts). */
  withheld: number;
  body: SealedBody | null;
  openings: Record<string, Opening>;
  contentSha256: string;
  signature: string;
  publicKey: string;
  /** false: not a record file at all, so nothing can be said about it. */
  readable: boolean;
  /** The separate timestamp in the file, to compare with Agora's; null when the file has none. */
  timestamp: { at: string; entry_hash: string } | null;
  badTimestamp: boolean;
}

const FIELDS = ["format", "canonical", "content_sha256", "signature", "openings", "seal", "how_to_verify", "statement"];

/** JSON with sorted keys and no spaces, exactly as the server writes it. */
export function canonicalJson(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonicalJson).join(",")}]`;
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o).sort().map((k) => `${JSON.stringify(k)}:${canonicalJson(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(v);
}

export async function sha256Text(text: string): Promise<string> {
  encodeURIComponent(text); // throws on half a character, which the hash would quietly read as a placeholder
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

const BODY_FORMAT = "agora-human-hand-record/v2";
const EXPORT_FORMAT = "agora-human-hand-export/v1";
export const MAX_FILE_BYTES = 5 * 1024 * 1024;

/** Whether some object in this (valid) JSON uses a name twice. Programs disagree on which one counts, so a reader could
 * be shown something else than what is checked. */
export function hasRepeatedNames(raw: string): boolean {
  const open: (Set<string> | null)[] = [];
  let last = "";
  for (const m of raw.matchAll(/"(?:[^"\\]|\\.)*"|[{}[\]:]/g)) {
    const t = m[0];
    if (t === "{") open.push(new Set());
    else if (t === "[") open.push(null);
    else if (t === "}" || t === "]") open.pop();
    else if (t === ":") {
      const names = open.at(-1), name = JSON.parse(last) as string;
      if (names?.has(name)) return true;
      names?.add(name);
    } else last = t;
  }
  return false;
}

const onlyKeys = (o: object | null | undefined, keys: string[]) => Object.keys(o ?? {}).every((k) => keys.includes(k));

interface ChainData { seq: number; prev_hash: string; sha256: string; seal_id: string; at: string; entry_hash: string }
export interface SealProof { seal_id: string; sha256: string; sealed_at: string; proofs: { method: string; data: ChainData }[] }

/** The separate timestamp is about this text and its entry adds up (that it is Agora's, only Agora can say). */
async function timestampOf(seal: SealProof, contentSha256: string): Promise<{ at: string; entry_hash: string } | null> {
  const own = seal.proofs.filter((p) => p.method === "local_chain").map((p) => p.data);
  if (seal.sha256 !== contentSha256 || !own.length) return null;
  for (const d of own) {
    const line = `agora-seal-chain/v1|${d.seq}|${d.prev_hash}|${d.sha256}|${d.seal_id}|${d.at}`;
    if (await sha256Text(line) !== d.entry_hash || d.sha256 !== contentSha256 || d.seal_id !== seal.seal_id || d.at !== seal.sealed_at) return null;
  }
  return { at: own[0]!.at, entry_hash: own[0]!.entry_hash };
}

export async function checkExport(raw: string): Promise<LocalCheck> {
  const unreadable: LocalCheck = { ok: false, readable: false, problems: ["This is not a readable Human Hand Record file."], withheld: 0, body: null, openings: {}, contentSha256: "", signature: "", publicKey: "", timestamp: null, badTimestamp: false };
  try {
    const b = JSON.parse(raw) as Record<string, unknown>;
    const text = b.canonical as string;
    const body = JSON.parse(text) as SealedBody & { work: string | null; format: string } & Record<string, unknown>;
    if (hasRepeatedNames(raw)) return unreadable;
    const openings = (b.openings ?? {}) as { work?: unknown; contributions?: Record<string, Opening> };
    const given = openings.contributions ?? {};
    const contentSha256 = await sha256Text(text);
    const problems: string[] = [];
    if (contentSha256 !== b.content_sha256) problems.push("The sealed text does not match its fingerprint.");
    let withheld = 0;
    let altered = Object.keys(given).some((n) => !body.contributions.some((c) => String(c.n) === n));
    for (const c of body.contributions) {
      const o = given[String(c.n)];
      if (!o) { withheld += 1; continue; }
      if (!onlyKeys(o, ["salt", "name", "summary", "evidence"])) altered = true;
      if (await sha256Text(canonicalJson({ salt: o.salt, name: o.name, summary: o.summary })) !== c.commitment) altered = true;
      const ev = o.evidence ?? [];
      if (!Array.isArray(ev) || ev.length > c.evidence.length) { altered = true; continue; }
      for (const [i, mark] of c.evidence.entries()) {
        if (!ev[i]) withheld += 1;
        else if (await sha256Text(canonicalJson(ev[i])) !== mark.commitment) altered = true;
      }
    }
    if (openings.work != null && await sha256Text(canonicalJson(openings.work)) !== body.work) altered = true;
    if (altered) problems.push("Some names, notes or references were altered after sealing.");
    const sig = (b.signature ?? {}) as { algorithm?: string; signature?: string; public_key?: string };
    const texts = ["statement", "how_to_verify"].every((k) => !(k in body) || body[k] === b[k]);
    if (!onlyKeys(b, FIELDS) || !onlyKeys(openings, ["work", "contributions"]) || !onlyKeys(sig, ["algorithm", "public_key", "signature"])
      || b.format !== EXPORT_FORMAT || body.format !== BODY_FORMAT || !texts) problems.push("The file has added or altered fields that the seal does not cover.");
    const timestamp = b.seal == null ? null : await timestampOf(b.seal as SealProof, contentSha256);
    return { ok: problems.length === 0, readable: true, problems, withheld, body, openings: given, contentSha256,
      signature: sig.algorithm === "ed25519" ? sig.signature ?? "" : "", publicKey: sig.public_key ?? "", timestamp, badTimestamp: b.seal != null && !timestamp };
  } catch {
    return unreadable;
  }
}
