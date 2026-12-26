/** In-memory mock of the vault routes. Stores what the client sends (ciphertext only), like the real server. */
import { sha256 } from "@noble/hashes/sha2.js";
import { fingerprint } from "@/lib/vault/fingerprint";

type Obj = Record<string, unknown>;
interface Key { pub: string; changed_at: string | null }
interface Hist { fingerprint: string; public_key: string; created_at: string; retired_at: string | null }
const WARN_MS = 72 * 3600_000;
let keys: Record<string, Key> = {};
let history: Record<string, Hist[]> = {};
let verified: Record<string, string> = {};
let entries: Obj[] = [];
let shares: Obj[] = [];
let log: Obj[] = [];
export function resetVault(): void {
  keys = {};
  history = {};
  verified = {};
  entries = [];
  shares = [];
  log = [];
}
/** Display names of the fixture people; anyone else shows their id. */
export const mockName = (id: unknown): string => ({ u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofia Almeida", u_kwame: "Kwame Mensah" })[String(id)] ?? String(id);
export const mockVaultKey = (uid: string): string | null => keys[uid]?.pub ?? null;

/** Only in a browser demo with features switched on (see ./features): a connection who has a vault and shares something. */
export const demoMode = (): boolean => {
  try { return typeof window !== "undefined" && !!window.localStorage.getItem("agora.mockFeatures"); } catch { return false; }
};
async function seedDemo(me: string, myPub: string): Promise<void> {
  if (keys.u_lin || !demoMode()) return;
  const { encryptEntry, generateIdentity, wrapKey } = await import("@/lib/vault/crypto");
  const lin = await generateIdentity();
  keys.u_lin = { pub: lin.publicKeyB64, changed_at: null };
  const { body, key } = await encryptEntry("Try the split-step scheme on the growing domain first. If the front speed scales with the square root of the growth rate, the noise term is not the cause.",
    lin.publicKeyB64, { title: "Front speed on growing domains", kind: "method" });
  const e = { ...body, id: id("ve"), owner_id: "u_lin", seal_id: id("seal"), created_at: new Date().toISOString(), timestamp: stamp() };
  entries.push(e);
  shares.push(newShare(e, "u_lin", me, await wrapKey(key, myPub), 72));
}
const stamp = () => ({ at: new Date().toISOString(), methods: { local_chain: "complete", opentimestamps: "pending" }, chain_seq: entries.length + 1, chain_entry_hash: "0".repeat(64) });
const newShare = (e: Obj, owner: string, to: string, wrapped: unknown, hours: number): Obj => ({ id: id("vs"), entry_id: e.id, owner_id: owner, recipient_id: to, wrapped_key: wrapped,
  recipient_fingerprint: keys[to] ? fingerprint(keys[to]!.pub) : null, recipient_key_changed: false, created_at: new Date().toISOString(),
  expires_at: new Date(Date.now() + hours * 3600_000).toISOString(), revoked_at: null, state: "active", view_only: true, watermark_id: id("wm") });
const shareOut = ({ wrapped_key: _w, ...s }: Obj): Obj => {
  void _w;
  const seen = log.filter((l) => l.share_id === s.id && l.action === "view");
  return { ...s, recipient_name: mockName(s.recipient_id), owner_name: mockName(s.owner_id), views: seen.length, last_viewed_at: seen.at(-1)?.at ?? null };
};
const recent = (k: Key) => !!k.changed_at && Date.now() - Date.parse(k.changed_at) < WARN_MS;
const keyOut = (uid: string, k: Key) => ({ user_id: uid, public_key: k.pub, alg: "x25519-hkdf-sha256-aes256gcm", fingerprint: fingerprint(k.pub),
  changed_at: k.changed_at, recently_changed: recent(k) });
function fpOut(me: string, uid: string, k: Key): Obj {
  const fp = fingerprint(k.pub);
  const v = verified[`${me}|${uid}`] ?? null;
  return { ...keyOut(uid, k), verified_fingerprint: v, verified_at: v ? new Date().toISOString() : null,
    status: v === null ? "unverified" : v === fp ? "verified" : "changed" };
}
/** Why a share or recovery piece for this key is refused (keys.check_share_target), or "". */
export function mockKeyConflict(uid: string, fp: unknown, ack: boolean): string {
  const k = keys[uid];
  if (!k) return "";
  if (fp && fp !== fingerprint(k.pub)) return "the recipient's vault key changed after you loaded it; check it again";
  return recent(k) && !ack ? "the recipient's vault key changed recently; compare safety numbers, then confirm" : "";
}
/** The seal of an entry as the server hands it out: one line of Agora's record that fits itself. */
function sealProof(e: Obj): Obj {
  const t = e.timestamp as Obj;
  const d: Obj = { seq: t.chain_seq, prev_hash: "0".repeat(64), sha256: e.sha256, seal_id: e.seal_id, at: t.at };
  const line = ["agora-seal-chain/v1", d.seq, d.prev_hash, d.sha256, d.seal_id, d.at].join("|");
  d.entry_hash = Array.from(sha256(new TextEncoder().encode(line)), (x) => x.toString(16).padStart(2, "0")).join("");
  return { method: "local_chain", status: "complete", data: d };
}
const id = (p: string) => `${p}_${Math.random().toString(36).slice(2, 10)}`;
const strip = (e: Obj) => {
  const { ciphertext: _c, nonce: _n, owner_id: _o, ...rest } = e;
  void _c; void _n; void _o;
  return { ...rest, commitment_legacy: rest.commit_alg !== "hmac-sha256-salted/v2",
    active_shares: shares.filter((s) => s.entry_id === e.id && s.state === "active").length };
};

export function vaultMock(method: string, path: string, body: unknown, me: string): { hit: boolean; out?: unknown; status?: number; error?: string } {
  const b = (body ?? {}) as Obj;
  let m: RegExpExecArray | null;
  if (method === "PUT" && path === "/vault/keys/me") {
    const pub = String(b.public_key);
    const cur = keys[me];
    const now = new Date().toISOString();
    if (cur && cur.pub !== pub) {
      // like the server: replacing a key needs the old key's fingerprint (the mock skips the fresh sign-in check)
      if (String(b.expected_fingerprint ?? "") !== fingerprint(cur.pub)) return { hit: true, status: 409, error: "You already have a vault key. Confirm the fingerprint of the key you are replacing." };
      for (const h of history[me] ?? []) if (!h.retired_at) h.retired_at = now;
      for (const s of shares) if (s.recipient_id === me && !s.revoked_at) s.recipient_key_changed = true;
      keys[me] = { pub, changed_at: now };
      (history[me] ??= []).push({ fingerprint: fingerprint(pub), public_key: pub, created_at: now, retired_at: null });
      return { hit: true, out: { ...keyOut(me, keys[me]!), replaced: true } };
    }
    if (!cur) {
      void seedDemo(me, pub);
      keys[me] = { pub, changed_at: null };
      history[me] = [{ fingerprint: fingerprint(pub), public_key: pub, created_at: now, retired_at: null }];
    }
    return { hit: true, out: { ...keyOut(me, keys[me]!), replaced: false } };
  }
  if (method === "GET" && path === "/vault/keys/me/history") return { hit: true, out: history[me] ?? [] };
  if ((m = /^\/vault\/keys\/([^/]+)(\/fingerprint|\/safety-number|\/verify)?$/.exec(path))) {
    const uid = m[1]!;
    const k = keys[uid];
    const sub = m[2] ?? "";
    if (method === "DELETE" && sub === "/verify") { delete verified[`${me}|${uid}`]; return { hit: true, out: { verified: false } }; }
    if (!k) return { hit: true, status: 404, error: "no vault key" };
    if (method === "GET" && !sub) return { hit: true, out: keyOut(uid, k) };
    if (method === "GET" && sub === "/fingerprint") return { hit: true, out: fpOut(me, uid, k) };
    if (method === "POST" && sub === "/verify") {
      if (String(b.fingerprint) !== fingerprint(k.pub)) return { hit: true, status: 409, error: "that fingerprint is not this member's current key" };
      verified[`${me}|${uid}`] = String(b.fingerprint);
      return { hit: true, out: fpOut(me, uid, k) };
    }
    if (method === "GET" && sub === "/safety-number") return { hit: true, status: 404, error: "computed on the device in the mock" };
  }
  if (method === "POST" && path === "/vault/entries") {
    const e = { ...b, id: id("ve"), owner_id: me, seal_id: id("seal"), created_at: new Date().toISOString(), timestamp: stamp() };
    entries.unshift(e);
    return { hit: true, out: strip(e) };
  }
  if (method === "POST" && path === "/vault/proofs/check") {
    const found = entries.find((e) => e.seal_id === b.seal_id && e.sha256 === b.sha256 && (e.timestamp as Obj).at === b.at && (sealProof(e).data as Obj).entry_hash === b.entry_hash);
    return { hit: true, out: { recorded: !!found, at: found ? b.at : null, outside: found ? "pending" : "none" } };
  }
  if (method === "GET" && path === "/vault/limits") return { hit: true, out: { max_content_bytes: 750_000, max_share_days: 90 } };
  if (method === "GET" && path === "/vault/entries") return { hit: true, out: entries.filter((e) => e.owner_id === me).map(strip) };
  if ((m = /^\/vault\/entries\/([^/]+)(\/.*)?$/.exec(path))) {
    const e = entries.find((x) => x.id === m![1] && x.owner_id === me);
    if (!e) return { hit: true, status: 404, error: "entry not found" };
    const sub = m[2] ?? "";
    if (method === "GET" && !sub) return { hit: true, out: { ...e } };
    if (method === "DELETE" && !sub) {
      entries = entries.filter((x) => x !== e);
      shares = shares.filter((s) => s.entry_id !== e.id);
      return { hit: true, out: { deleted: true } };
    }
    if (method === "GET" && sub === "/proof") return { hit: true, out: { seal_id: e.seal_id, sha256: e.sha256, sealed_at: (e.timestamp as Obj).at, proofs: [sealProof(e)], mock: true } };
    if (method === "PUT" && sub === "/owner-key") { e.owner_wrapped_key = b.owner_wrapped_key; return { hit: true, out: strip(e) }; }
    if (method === "GET" && sub === "/shares") return { hit: true, out: shares.filter((s) => s.entry_id === e.id).map(shareOut).reverse() };
    if (method === "GET" && sub === "/access-log") return { hit: true, out: log.filter((l) => l.entry_id === e.id) };
    if (method === "POST" && sub === "/shares") {
      const no = mockKeyConflict(String(b.recipient_id), b.recipient_fingerprint, !!b.acknowledge_key_change);
      if (no) return { hit: true, status: 409, error: no };
      const again = shares.find((s) => s.entry_id === e.id && s.recipient_id === b.recipient_id && s.state === "active" && JSON.stringify(s.wrapped_key) === JSON.stringify(b.wrapped_key));
      if (again) return { hit: true, out: shareOut(again) }; // sent twice
      const hours = Number(b.expires_in_hours ?? 72);
      for (const old of shares) if (old.entry_id === e.id && old.recipient_id === b.recipient_id && old.state === "active") Object.assign(old, { state: "revoked", revoked_at: new Date().toISOString() });
      const s = newShare(e, me, String(b.recipient_id), b.wrapped_key, hours);
      shares.push(s);
      return { hit: true, out: shareOut(s) };
    }
  }
  if (method === "POST" && (m = /^\/vault\/shares\/([^/]+)\/revoke$/.exec(path))) {
    const s = shares.find((x) => x.id === m![1] && x.owner_id === me);
    if (!s) return { hit: true, status: 404, error: "share not found" };
    Object.assign(s, { revoked_at: new Date().toISOString(), state: "revoked" });
    return { hit: true, out: s };
  }
  if (method === "GET" && path === "/vault/shared-with-me") return { hit: true, out: shares.filter((s) => s.recipient_id === me && s.state === "active").map(shareOut) };
  if (method === "GET" && (m = /^\/vault\/shares\/([^/]+)\/content$/.exec(path))) {
    const s = shares.find((x) => x.id === m![1] && x.recipient_id === me);
    if (!s) return { hit: true, status: 404, error: "share not found" };
    log.push({ entry_id: s.entry_id, share_id: s.id, user_id: me, name: mockName(me), action: s.state === "active" ? "view" : `denied_${String(s.state)}`, at: new Date().toISOString() });
    if (s.state !== "active") return { hit: true, status: 410, error: `share is ${String(s.state)}` };
    const e = entries.find((x) => x.id === s.entry_id)!;
    return { hit: true, out: { share_id: s.id, entry_id: e.id, kind: e.kind, sha256: e.sha256, commit_alg: e.commit_alg, recipient_key_changed: s.recipient_key_changed, seal_id: e.seal_id, ciphertext: e.ciphertext, nonce: e.nonce,
      encrypted_meta: e.encrypted_meta ?? null, wrapped_key: s.wrapped_key, view_only: true, watermark_id: s.watermark_id, expires_at: s.expires_at,
      notice: "View-only, watermarked and expiring. Show the watermark id on every rendered page." } };
  }
  return { hit: false };
}
