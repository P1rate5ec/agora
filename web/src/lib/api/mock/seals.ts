/** In-memory mock of the seal routes. Proof files are real: entries recompute and carry a valid (sample-key) signature. */
import { ed25519 } from "@noble/curves/ed25519.js";
import { sha256 as sha } from "@noble/hashes/sha2.js";
import { bytesToHex, utf8ToBytes } from "@noble/hashes/utils.js";
import { BLINDED, blind } from "@/lib/evidence/proof";
import { fromBase64 } from "@/lib/evidence/base64";
import type { Rule, RuleIn } from "../seals";
import { MISS, ago, fail, hash, nameOf, newId, nowIso, ok, type Obj, type Res } from "./evidence";

const KEY = new Uint8Array(32).fill(7);  // sample key, used by this mock only
interface S { id: string; owner: string; title: string; note: string; filename: string; sha256: string; alg: string; salt: string | null; at: string; seq: number; prev: string; entry: string;
  rule: Rule | null; approvals: Record<string, string>; released: string | null; payload: string | null }
let rows: S[] = [];
let head = { seq: 0, hash: "0".repeat(64) };

function add(owner: string, title: string, sha256: string, o: Partial<S> = {}): S {
  const id = o.id ?? newId("seal"), at = o.at ?? nowIso(), seq = head.seq + 1, prev = head.hash;
  const entry = hash(`agora-seal-chain/v1|${seq}|${prev}|${sha256}|${id}|${at}`);
  head = { seq, hash: entry };
  const s: S = { note: "", filename: "", alg: "sha256", salt: null, rule: null, approvals: {}, released: null, payload: null, ...o, id, owner, title, sha256, at, seq, prev, entry };
  rows.unshift(s);
  return s;
}
export function resetSeals(): void {
  rows = [];
  head = { seq: 0, hash: "0".repeat(64) };
  const code = hash("sample code");
  add("u_ada", "Soil core protocol, first draft", blind(hash("soil core protocol\n"), code), { id: "seal_protocol", alg: BLINDED, salt: code, at: ago(40), note: "Before the first field trip.", filename: "protocol.txt" });
  add("u_ada", "Prediction for the bloom date", blind(hash("bloom on day 121"), code), { id: "seal_pair", alg: BLINDED, salt: code, at: ago(9), filename: "prediction.txt", payload: btoa("bloom on day 121"),
    rule: { type: "all_of", approvers: ["u_lin", "u_old"], k: 2, not_before: null, recipients: [] }, approvals: { u_lin: ago(2) } });
  add("u_ada", "Lab passwords and where things are", blind(hash("shelf 3"), code), { id: "seal_quiet", alg: BLINDED, salt: code, at: ago(70), filename: "handover.txt", payload: btoa("Everything is on shelf 3."),
    rule: { type: "inactivity", approvers: [], k: 0, not_before: null, inactive_days: 90, last_check_in: ago(70), warned_at: null, recipients: ["u_lin"] } });
  add("u_lin", "Lin's prediction, sealed", blind(hash("day 118"), code), { id: "seal_ask", alg: BLINDED, salt: code, at: ago(1), payload: btoa("bloom on day 118"), filename: "lin.txt",
    rule: { type: "all_of", approvers: ["u_ada"], k: 1, not_before: null, recipients: [] } });
}
resetSeals();

function settle(s: S): void {
  const r = s.rule;
  if (!r || s.released || r.type === "inactivity") return;
  if (r.not_before && Date.parse(r.not_before) > Date.now()) return;
  const need = r.type === "k_of_n" ? r.k ?? 1 : r.approvers?.length ?? 0;
  if (Object.keys(s.approvals).length >= need) s.released = nowIso();
}
const person = (u: string) => ({ user_id: u, name: nameOf(u), gone: u === "u_old" });
function view(s: S, me: string): Obj {
  const owner = s.owner === me, r = s.rule, approvers = r?.approvers ?? [];
  return { seal_id: s.id, owner_id: s.owner, owner_name: nameOf(s.owner), is_owner: owner, kind: "document", title: s.title, sha256: owner || s.released ? s.sha256 : null, created_at: s.at,
    meta: owner ? { title: s.title, ...(s.note ? { note: s.note } : {}), ...(s.filename ? { filename: s.filename } : {}) } : { title: s.title },
    commit_alg: s.alg, origin: "member", release_policy: r, released: !!s.released, released_at: s.released, has_ciphertext: s.payload !== null,
    timestamp: { at: s.at, methods: { local_chain: "complete" }, chain_seq: s.seq, chain_entry_hash: s.entry },
    approvers: approvers.map((u) => ({ ...person(u), approved_at: s.approvals[u] ?? null })), recipients: owner ? (r?.recipients ?? []).map(person) : [],
    my_approval: s.approvals[me] ?? null, can_approve: approvers.includes(me) && !s.released && !s.approvals[me], can_open: s.payload !== null && (owner || !!s.released),
    opens_after: owner && r?.type === "inactivity" ? new Date(Date.parse(r.last_check_in!) + r.inactive_days! * 86_400_000).toISOString() : null, code_kept: owner && s.salt !== null };
}
function rule(r: RuleIn | null | undefined): Rule | null {
  return r ? { ...r, approvers: r.approvers ?? [], k: r.k ?? r.approvers?.length ?? 0, ...(r.type === "inactivity" ? { last_check_in: nowIso(), warned_at: null } : {}) } : null;
}
const named = (s: S) => [...(s.rule?.approvers ?? []), ...(s.rule?.recipients ?? [])];

export function sealsMock(method: string, path: string, body: unknown, me: string): Res {
  if (!path.startsWith("/seal/")) return MISS;
  const b = (body ?? {}) as Obj;
  if (method === "GET") {
    if (path === "/seal/mine") return ok(rows.filter((s) => s.owner === me).map((s) => view(s, me)));
    if (path === "/seal/shared") return ok(rows.filter((s) => s.owner !== me && ((s.rule?.approvers ?? []).includes(me) || (s.released && named(s).includes(me)))).map((s) => view(s, me)));
    if (path === "/seal/keys") return ok({ algorithm: "ed25519", domain: "agora-seal-signature/v1", keys: [{ key_version: "sample", public_key: bytesToHex(ed25519.getPublicKey(KEY)), current: true, test_key: true }] });
    if (path === "/seal/chain") return ok({ length: head.seq, head_hash: head.hash, at: rows[0]?.at ?? null, outside_timestamps: [] });
  }
  if (method === "POST" && (path === "/seal/hash" || path === "/seal/payload")) {
    const r = rule(b.release_policy as RuleIn | null);
    if (r?.not_before && Date.parse(r.not_before) <= Date.now()) return fail(400, "choose an opening date in the future");
    const meta = (b.meta ?? {}) as Obj;
    const o: Partial<S> = { note: String(b.note ?? ""), filename: String(meta.filename ?? ""), rule: r };
    if (path === "/seal/hash") return ok(view(add(me, String(b.title), String(b.sha256), { ...o, alg: String(b.commit_alg ?? "sha256"), salt: (b.salt as string) ?? null }), me));
    const payload = String(b.payload_b64), code = hash(String(Math.random()));
    return ok(view(add(me, String(b.title), blind(bytesToHex(sha(fromBase64(payload))), code), { ...o, alg: BLINDED, salt: code, payload }), me));
  }
  const m = /^\/seal\/([^/]+)(?:\/(.*))?$/.exec(path);
  if (!m) return MISS;
  const s = rows.find((x) => x.id === decodeURIComponent(m[1]!)), sub = m[2] ?? "";
  if (!s || !(s.owner === me || (s.rule?.approvers ?? []).includes(me) || (s.released && named(s).includes(me)))) return fail(404, "seal not found");
  const owner = s.owner === me;
  if (method === "GET" && !sub) return ok(view(s, me));
  if (method === "GET" && sub === "proof") {
    return ok({ format: "agora-seal-proof/v1", seal_id: s.id, kind: "document", sha256: s.sha256, hash_algorithm: "sha256", sealed_at: s.at,
      blinding: { commit_alg: s.alg, salt: owner || s.released ? s.salt : null },
      proofs: [{ method: "local_chain", status: "complete", data: { seq: s.seq, prev_hash: s.prev, sha256: s.sha256, seal_id: s.id, at: s.at, entry_hash: s.entry } }], sandbox: false,
      signature: { alg: "ed25519", public_key: bytesToHex(ed25519.getPublicKey(KEY)), signature: bytesToHex(ed25519.sign(utf8ToBytes(`agora-seal-signature/v1|${s.entry}`), KEY)) },
      statement: "Sample proof from the preview." });
  }
  if (method === "GET" && sub === "payload") return s.payload !== null && (owner || s.released) ? ok({ seal_id: s.id, payload_b64: s.payload, filename: s.filename }) : fail(403, "not released yet");
  if (sub === "approve") {
    if (!(s.rule?.approvers ?? []).includes(me)) return fail(403, "not an approver for this seal");
    if (s.released) return fail(409, "this seal is already open");
    if (method === "POST") s.approvals[me] = nowIso(); else delete s.approvals[me];
    settle(s);
    return ok(view(s, me));
  }
  if (!owner) return fail(403, "only the owner can do this");
  if (method === "DELETE" && !sub) { rows = rows.filter((x) => x !== s); return ok(); }
  if (method === "POST" && sub === "check-in" && s.rule?.type === "inactivity") { s.rule = { ...s.rule, last_check_in: nowIso(), warned_at: null }; return ok(view(s, me)); }
  if (method === "POST" && sub === "approvers/replace" && s.rule) {
    s.rule = { ...s.rule, approvers: (s.rule.approvers ?? []).map((u) => (u === b.old_user_id ? String(b.new_user_id) : u)) };
    return ok(view(s, me));
  }
  return MISS;
}
