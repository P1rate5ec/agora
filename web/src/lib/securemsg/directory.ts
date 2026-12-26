/**
 * Ask Agora for people's current keys and check the answer before trust.ts folds it into what is pinned: fingerprints
 * are computed here from the keys themselves, and the list of device changes must extend the one seen before.
 */
import type { HistoryEntry, PublicDevice, SecureApi } from "@/lib/api/securemsg";
import { SecureError, canonicalText, sha256Hex, utf8 } from "./base";
import { checkPublicKey, checkStatement, fingerprintOf } from "./pgp";
import { hybridVerify, SUITE as PQ_SUITE, verifyBundle } from "./protocol";
import { contactOf, noteDirectory, trustedPins, type Seen } from "./trust";
import type { Contact, VaultState } from "./types";
import type { Vault } from "./vault";

/** Uppercase hex: the OpenPGP fingerprint, or SHA-256 over the two post-quantum identity keys. */
export async function deviceFingerprint(d: Pick<PublicDevice, "suite" | "openpgp_key" | "bundle">): Promise<string | null> {
  try {
    if (d.suite === "openpgp") return d.openpgp_key ? await fingerprintOf(d.openpgp_key) : null;
    if (d.suite === PQ_SUITE && d.bundle) return (await sha256Hex(utf8(d.bundle.ik_ed25519 + d.bundle.ik_mldsa65))).toUpperCase();
  } catch (e) {
    if (isOffline(e)) throw e; // not loaded is not the same as unreadable
  }
  return null;
}
export const isOffline = (e: unknown): boolean => e instanceof SecureError && e.code === "offline";

/** Which listed keys can really be used. One bad key of one device never stops the rest. */
async function sortOut(listed: PublicDevice[]): Promise<{ good: PublicDevice[]; unusable: string[] }> {
  const good: PublicDevice[] = [];
  const unusable: string[] = [];
  for (const d of listed) {
    const fpr = await deviceFingerprint(d);
    if (!fpr || typeof d.device_id !== "string") continue;
    const ok = d.suite === "openpgp" ? await checkPublicKey(d.openpgp_key!).then(() => true, (e: unknown) => { if (isOffline(e)) throw e; return false; }) : verifyBundle(d.bundle!);
    if (ok) good.push({ ...d, fingerprint: fpr }); else unusable.push(fpr);
  }
  return { good, unusable };
}

const APPROVE = "agora-securemsg/approve/v1";
/** `approved` entries carry a statement signed by the approving device. True only when that device is accepted here and
 * had not been removed (`gone`) by then: the word of a removed device counts for nothing. */
async function endorsedBy(e: HistoryEntry, c: Contact | undefined, gone: Set<string>): Promise<boolean> {
  const by = trustedPins(c).find((p) => p.fpr === e.by_fingerprint && !gone.has(p.fpr));
  if (!by || e.event !== "approved" || !e.statement || !e.signature) return false;
  const nonce = e.statement.split("|").pop() ?? "";
  if (!/^[A-Za-z0-9_-]{43}$/.test(nonce)) return false;
  if (e.statement !== [APPROVE, e.user_id, e.by_device_id, by.fpr, e.device_id, e.fingerprint, nonce].join("|")) return false;
  if (by.suite === "openpgp") return typeof e.signature === "string" && by.openpgp_key !== null && checkStatement(e.statement, e.signature, by.openpgp_key);
  return typeof e.signature === "object" && !!by.bundle && hybridVerify(by.bundle.ik_ed25519, by.bundle.ik_mldsa65, utf8(e.statement), e.signature);
}

interface Chain { ok: boolean; hist: Contact["hist"]; endorsed: Set<string>; reset: boolean; live: Set<string> | null }
/** Fetch what changed since the last visit and check that it continues the same chain, entry by entry. */
export async function checkHistory(api: SecureApi, user: string, c: Contact | undefined, info: { seq: number; head: string }, conv?: string): Promise<Chain> {
  const was = c?.hist ?? { seq: 0, head: "" };
  const out: Chain = { ok: true, hist: { seq: info.seq, head: info.head }, endorsed: new Set(), reset: false, live: was.seq === 0 ? new Set() : null };
  const broken = { ...out, ok: false };
  if (info.seq < was.seq || (info.seq === was.seq && info.head !== was.head)) return broken;
  const gone = new Set<string>();
  let { seq, head } = was;
  while (seq < info.seq) {
    const { entries } = await api.history(user, seq, conv);
    if (!entries.length) return broken;
    for (const e of entries) {
      const { hash, ...rest } = e;
      if (e.user_id !== user || e.seq !== seq + 1 || e.prev !== head || hash !== (await sha256Hex(utf8(canonicalText(rest))))) return broken;
      seq = e.seq;
      head = hash;
      if (e.event === "reset") { out.reset = true; out.live?.clear(); }
      if (e.event === "removed") { out.live?.delete(e.fingerprint); gone.add(e.fingerprint); } else out.live?.add(e.fingerprint);
      if (await endorsedBy(e, c, gone)) out.endorsed.add(e.fingerprint);
      if (seq === info.seq) break;
    }
  }
  return head === info.head ? out : broken;
}

export interface Lookup { seen: Record<string, Seen>; unusable: string[]; absent: string[] }
/** Look people up and check the answers. Nothing is stored yet (see `refreshPeople`). */
export async function lookUp(api: SecureApi, s: VaultState, users: string[], conv?: string): Promise<Lookup> {
  const ids = [...new Set(users)];
  const out: Lookup = { seen: {}, unusable: [], absent: [] };
  for (let i = 0; i < ids.length; i += 50) {
    const batch = ids.slice(i, i + 50);
    const dir = await api.bundles(batch, conv);
    for (const u of batch) {
      const info = dir.info[u];
      const listed = (dir.users[u] ?? []).filter((d) => d.suite === s.mode);
      if (!info && !listed.length) { out.absent.push(u); continue; }
      const { good, unusable } = await sortOut(listed);
      if (listed.length && !good.length) out.unusable.push(u);
      const chain = info ? await checkHistory(api, u, s.contacts[u], { seq: info.history_seq, head: info.history_head }, conv)
        : { ok: false, hist: null, endorsed: new Set<string>(), reset: false, live: null };
      // Seen from the start, the history must account for every listed device.
      const strays = chain.live && good.some((d) => !chain.live!.has(d.fingerprint));
      out.seen[u] = { devices: good, unusable, hist: chain.hist, endorsed: chain.endorsed, reset: chain.reset, broken: !chain.ok || !!strays, name: info?.display_name ?? null };
    }
  }
  return out;
}

export async function refreshPeople(api: SecureApi, vault: Vault, users: string[], conv?: string): Promise<Lookup> {
  const found = await lookUp(api, vault.state, users, conv);
  await vault.commit((s) => {
    const now = Date.now();
    for (const [u, seen] of Object.entries(found.seen)) {
      // Another tab may have moved on meanwhile: an older answer must not look like a rewritten history.
      const have = contactOf(s, u).hist;
      if (!seen.broken && have && seen.hist && seen.hist.seq < have.seq) continue;
      noteDirectory(s, u, seen, now);
    }
  });
  return found;
}
