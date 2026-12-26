/** In-memory mock of the vault key recovery routes. Stores only what the client sends, like the real server. */
import { fingerprint } from "@/lib/vault/fingerprint";
import { ApiError } from "../http";
import { mockKeyConflict, mockName, mockVaultKey } from "./vault";

type Obj = Record<string, unknown>;
type Out = { hit: boolean; out?: unknown; status?: number; error?: string };
const DAY = 86_400_000;
let backups: Record<string, Obj> = {};
let sets: Record<string, { threshold: number; key_check: string; shares: { contact_id: string; envelope: unknown; recipient_fingerprint?: string }[] }> = {};
let staleSignIn = false;
let reqs: Obj[] = [];
let responses: { request_id: string; contact_id: string; decision: string; envelope: unknown }[] = [];
export function resetVaultBackup(): void {
  backups = {};
  staleSignIn = false;
  sets = {};
  reqs = [];
  responses = [];
}
/** Tests/demo only: end the 24-hour waiting period of every open request. */
export function mockEndRecoveryWait(): void {
  for (const r of reqs) r.release_at = new Date(Date.now() - 1000).toISOString();
}
/** Tests only: the sign-in is too old to replace or delete the backup. */
export function mockStaleSignIn(v = true): void { staleSignIn = v; }
const reauth = () => new ApiError(401, "sign in again to change your vault recovery key", { code: "reauth_required" });
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const id = () => `vrr_${Math.random().toString(36).slice(2, 10)}`;
const ok = (out: unknown): Out => ({ hit: true, out });
const err = (status: number, error: string): Out => ({ hit: true, status, error });
const isOpen = (r: Obj) => r.status === "open" && Date.parse(String(r.expires_at)) > Date.now();
const released = (r: Obj) => isOpen(r) && Date.parse(String(r.release_at)) <= Date.now();

/** A piece made for a key the contact no longer uses cannot be opened with their present one. */
function helpState(s: { contact_id: string; recipient_fingerprint?: string }): { can_help: boolean; key_changed: boolean } {
  const pub = mockVaultKey(s.contact_id);
  const changed = !!pub && !!s.recipient_fingerprint && fingerprint(pub) !== s.recipient_fingerprint;
  return { can_help: !changed, key_changed: changed };
}
function view(r: Obj): Obj {
  if (r.status === "open" && !isOpen(r)) r.status = "expired";
  const set = sets[String(r.owner_id)];
  const rs = responses.filter((x) => x.request_id === r.id);
  const approved = rs.filter((x) => x.decision === "approved");
  return { ...r, approvals: approved.length, released: released(r), shares: released(r) ? approved.map((x) => x.envelope) : [],
    contacts: (set?.shares ?? []).map((s) => ({ contact_id: s.contact_id, display_name: mockName(s.contact_id),
      state: rs.find((x) => x.contact_id === s.contact_id)?.decision ?? "pending" })) };
}

export function vaultBackupMock(method: string, path: string, body: unknown, me: string): Out {
  const b = (body ?? {}) as Obj;
  let m: RegExpExecArray | null;
  if (path === "/vault/keys/me/backup") {
    if (method === "PUT") {
      const now = new Date().toISOString();
      const old = backups[me];
      if (old && ["ciphertext", "nonce", "key_check"].every((k) => old[k] === b[k])) return ok({ ...old, can_change: !staleSignIn }); // sent twice
      if (old && b.expected_key_check !== old.key_check) return err(409, "you already have a recovery key; reload the page and look at it before replacing it");
      if (old && staleSignIn) throw reauth();
      const mine = mockVaultKey(me);
      const fp = b.key_fingerprint ?? (mine ? fingerprint(mine) : null);
      let previous = (old?.previous ?? []) as Obj[];
      if (old && old.key_fingerprint !== fp) {
        const { version: _v, previous: _p, ...copy } = old;
        void _v; void _p;
        previous = [{ ...copy, replaced_at: now }, ...previous];
      }
      if (old && old.key_check !== b.key_check) delete sets[me];
      backups[me] = { version: 1, ciphertext: b.ciphertext, nonce: b.nonce, key_check: b.key_check, key_fingerprint: fp, previous,
        created_at: old?.created_at ?? now, updated_at: now };
      return ok({ ...backups[me], can_change: !staleSignIn });
    }
    if (method === "GET") return backups[me] ? ok({ ...backups[me], can_change: !staleSignIn }) : err(404, "no backup");
    if (method === "DELETE" && staleSignIn) throw reauth();
    if (method === "DELETE") { const had = !!backups[me]; delete backups[me]; delete sets[me]; return ok({ deleted: had }); }
  }
  if (path === "/vault/keys/me/backup/previous" && method === "DELETE") {
    if (staleSignIn) throw reauth();
    const had = ((backups[me]?.previous ?? []) as Obj[]).length > 0;
    if (backups[me]) backups[me].previous = [];
    return ok({ deleted: had });
  }
  if (path === "/vault/recovery/contacts") {
    if (method !== "GET" && staleSignIn) throw reauth();
    if (method === "PUT") {
      if (!backups[me]) return err(409, "set up a recovery key backup first");
      const shares = (b.shares ?? []) as { contact_id: string; envelope: unknown; recipient_fingerprint?: string; acknowledge_key_change?: boolean }[];
      for (const s of shares) {
        const no = mockKeyConflict(s.contact_id, s.recipient_fingerprint, !!s.acknowledge_key_change);
        if (no) return err(409, no);
      }
      const t = Number(b.threshold);
      if (shares.length < 3 || shares.length > 5 || t < 2 || t > shares.length) return err(422, "choose 3 to 5 contacts and a valid threshold");
      sets[me] = { threshold: t, key_check: String(backups[me].key_check), shares };
    }
    if (method === "DELETE") { delete sets[me]; return ok({ deleted: true }); }
    const s = sets[me];
    return ok({ can_change: !staleSignIn, threshold: s?.threshold ?? null, matches_backup: !!s && s.key_check === backups[me]?.key_check, updated_at: s ? new Date().toISOString() : null,
      contacts: (s?.shares ?? []).map((x) => ({ contact_id: x.contact_id, display_name: mockName(x.contact_id), ...helpState(x) })) });
  }
  if (method === "GET" && path === "/vault/recovery/held") {
    return ok(Object.entries(sets).filter(([, s]) => s.shares.some((x) => x.contact_id === me))
      .map(([owner, s]) => ({ owner_id: owner, display_name: mockName(owner), threshold: s.threshold, since: new Date().toISOString() })));
  }
  if (method === "DELETE" && (m = /^\/vault\/recovery\/held\/([^/]+)$/.exec(path))) {
    const s = sets[m[1]!];
    if (!s?.shares.some((x) => x.contact_id === me)) return err(404, "you hold no recovery piece for this member");
    s.shares = s.shares.filter((x) => x.contact_id !== me);
    return ok({ held: false });
  }
  if (method === "POST" && path === "/vault/recovery/requests") {
    if (!sets[me]) return err(409, "you have no trusted contacts set up");
    if (reqs.some((r) => r.owner_id === me && isOpen(r))) return err(409, "you already have an open recovery request");
    const now = Date.now();
    const r: Obj = { id: id(), owner_id: me, status: "open", threshold: sets[me].threshold, temp_public_key: b.temp_public_key,
      created_at: new Date(now).toISOString(), release_at: new Date(now + DAY).toISOString(), expires_at: new Date(now + 7 * DAY).toISOString() };
    reqs.push(r);
    return ok(view(r));
  }
  if (method === "GET" && path === "/vault/recovery/requests/mine") {
    const mine = reqs.filter((r) => r.owner_id === me);
    return ok(mine.length ? view(mine[mine.length - 1]!) : null);
  }
  if (method === "GET" && path === "/vault/recovery/requests/incoming") {
    return ok(reqs.filter((r) => isOpen(r) && !responses.some((x) => x.request_id === r.id && x.contact_id === me)).flatMap((r) => {
      const share = sets[String(r.owner_id)]?.shares.find((s) => s.contact_id === me);
      return share ? [{ id: r.id, owner_id: r.owner_id, display_name: mockName(r.owner_id), created_at: r.created_at, expires_at: r.expires_at,
        temp_public_key: r.temp_public_key, my_envelope: share.envelope }] : [];
    }));
  }
  if ((m = /^\/vault\/recovery\/requests\/([^/]+)(\/[a-z]+)?$/.exec(path))) {
    const r = reqs.find((x) => x.id === m![1]);
    if (!r) return err(404, "recovery request not found");
    const sub = m[2] ?? "";
    if (sub === "/approve" || sub === "/decline") {
      if (!sets[String(r.owner_id)]?.shares.some((s) => s.contact_id === me)) return err(404, "recovery request not found");
      const decision = sub === "/approve" ? "approved" : "declined";
      const given = responses.find((x) => x.request_id === r.id && x.contact_id === me);
      if (given?.decision === decision && (decision === "declined" || same(given.envelope, b.envelope))) return ok({ request_id: r.id, decision }); // sent twice
      if (!isOpen(r)) return err(409, `request is ${String(r.status)}`);
      if (given) return err(409, "you already answered this request");
      responses.push({ request_id: String(r.id), contact_id: me, decision, envelope: decision === "approved" ? b.envelope : null });
      return ok({ request_id: r.id, decision });
    }
    if (r.owner_id !== me) return err(404, "recovery request not found");
    if (method === "GET" && !sub) return ok(view(r));
    if (sub === "/cancel") { if (r.status === "cancelled") return ok(view(r)); if (!isOpen(r)) return err(409, "request is closed"); r.status = "cancelled"; return ok(view(r)); }
    if (sub === "/complete") { if (r.status === "completed") return ok(view(r)); if (!released(r)) return err(409, "shares are not released yet"); r.status = "completed"; return ok(view(r)); }
  }
  return { hit: false };
}
