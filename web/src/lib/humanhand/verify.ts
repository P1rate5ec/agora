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
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function checkExport(raw: string): Promise<LocalCheck> {
  const unreadable: LocalCheck = { ok: false, problems: ["This is not a readable Human Hand Record file."], withheld: 0, body: null, openings: {}, contentSha256: "", signature: "" };
  try {
    const b = JSON.parse(raw) as Record<string, unknown>;
    const text = b.canonical as string;
    const body = JSON.parse(text) as SealedBody & { work: string | null };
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
      if (await sha256Text(canonicalJson({ salt: o.salt, name: o.name, summary: o.summary })) !== c.commitment) altered = true;
      const ev = o.evidence ?? [];
      if (ev.length > c.evidence.length) altered = true;
      for (const [i, mark] of c.evidence.entries()) {
        if (!ev[i]) withheld += 1;
        else if (await sha256Text(canonicalJson(ev[i])) !== mark.commitment) altered = true;
      }
    }
    if (openings.work != null && await sha256Text(canonicalJson(openings.work)) !== body.work) altered = true;
    if (altered) problems.push("Some names, notes or references were altered after sealing.");
    if (Object.keys(b).some((k) => !FIELDS.includes(k))) problems.push("The file has added fields that the seal does not cover.");
    const signature = (b.signature as { signature?: string } | null)?.signature ?? "";
    return { ok: problems.length === 0, problems, withheld, body, openings: given, contentSha256, signature };
  } catch {
    return unreadable;
  }
}
