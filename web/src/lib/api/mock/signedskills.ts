/** In-memory mock of Signed Skills (shapes match services/agora/modules/signedskills/router.py). Signatures are real, so
 * the browser's own checks work on the sample data. */
import { ed25519 } from "@noble/curves/ed25519.js";
import { b64, contentHash, keyId, keyProofMessage, revocationsMessage, statementMessage, verify, type Role, type Statement } from "@/lib/signedskills/canonical";
import type { Finding, Install, MemberKey, Place, Signer, SkillDraft, SkillVersion, TestRun, VersionStatus } from "../signedskills";

type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out?: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const DAY = 86_400_000;
const ago = (days: number) => new Date(Date.now() - days * DAY).toISOString();
const seedKey = (n: number) => new Uint8Array(32).fill(n);
const pub = (secret: Uint8Array) => b64(ed25519.getPublicKey(secret));
const AGORA = seedKey(7);
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez" };

interface Row { id: string; skill: string; author: string; version: number; status: VersionStatus; content: Obj; sha: string; created: string; published: string | null;
  results: TestRun | null; runs: number; signers: Signer[]; installs: number; scan: { clean: boolean; findings: Finding[]; requested_scopes: string[] }; gone: { why: string; reason: string; at: string } | null }
interface Put { id: string; skill: string; version: string; place: Place; at: string }

const statement = (r: Row, role: Role, signer: string): Statement => ({ role, skill_id: r.skill, name: String(r.content.name), version: r.version, author_id: r.author, signer_id: signer, sha256: r.sha });
function signer(r: Row, kind: Role, id: string, secret: Uint8Array, extra: Obj = {}): Signer {
  const st = { ...statement(r, kind, id), ...extra };
  return { signer_id: id, kind, name: kind === "agora" ? "Agora" : NAMES[id] ?? "A member", public_key: pub(secret), key_id: keyId(pub(secret)), signed_at: new Date().toISOString(), signature: b64(ed25519.sign(statementMessage(st), secret)), statement: { ...st }, valid: true };
}
function countersign(r: Row): void {
  const a = r.signers.find((s) => s.kind === "author")!;
  const n = r.results!.total;
  r.signers.push(signer(r, "agora", "agora", AGORA, { author_key: a.public_key, author_signature: a.signature, tests_passed: n, tests_total: n, text_check: "clean", key_id: keyId(pub(AGORA)), signed_at: new Date().toISOString() }));
  r.status = "published";
  r.published = new Date().toISOString();
}
function row(id: string, skill: string, author: string, version: number, d: SkillDraft, created: string): Row {
  const content = { ...d, tests: d.tests.map((t, i) => ({ ...t, name: t.name || `Test ${i + 1}` })), version, skill_id: skill };
  const bad = /ignore (all |any )?(the )?(previous|earlier) (instructions|rules)/i.test(d.instructions);
  return { id, skill, author, version, status: "draft", content, sha: contentHash(content), created, published: null, results: null, runs: 0, signers: [], installs: 0, gone: null,
    scan: { clean: !bad, findings: bad ? [{ severity: "high", why: "tells the assistant to set earlier rules aside", where: "instructions" }] : [], requested_scopes: [] } };
}
const passAll = (d: SkillDraft): TestRun => ({ cases: d.tests.map((t) => ({ name: t.name, passed: true, failures: [], output: "The axis label is missing its unit: use \"Time (s)\"." })), passed: d.tests.length, total: d.tests.length, complete: true });

const PLOT: SkillDraft = { name: "Plot checker", description: "Checks axis labels, units and colour use in a figure before you submit it.", changes: "",
  instructions: "When someone describes a figure, check in this order:\n1. Every axis has a label and a unit.\n2. The colours stay apart for colour-blind readers.\n3. Error bars are explained.\nSay what is missing first. If everything is fine, say so in one line.",
  tools: [], tests: [{ name: "Missing unit", input: "My x axis says Time. Is that fine?", expect: { contains: ["unit"] } }, { name: "Stays short", input: "All axes have units and the error bars are explained.", expect: { max_chars: 600, not_contains: ["cannot"] } }] };
const CITE: SkillDraft = { name: "Careful citations", description: "Asks for a source for every claim and marks the ones it could not check.", changes: "Also marks preprints.",
  instructions: "Give a source for every claim about a paper. Mark preprints. If you are not sure a source exists, say so.", tools: [],
  tests: [{ name: "Unsure source", input: "Which paper first showed this?", expect: { contains: ["source"] } }] };

function seed() {
  const lin = seedKey(3), sofia = seedKey(4);
  const plot = row("sk_1", "skill_plot", "u_lin", 1, PLOT, ago(30));
  plot.results = passAll(PLOT); plot.runs = 1; plot.installs = 14;
  plot.signers.push(signer(plot, "author", "u_lin", lin));
  countersign(plot);
  plot.signers.push(signer(plot, "endorse", "u_sofia", sofia));
  plot.published = ago(29);
  const c1 = row("sk_2", "skill_cite", "u_sofia", 1, { ...CITE, changes: "", instructions: "Give a source for every claim about a paper." }, ago(20));
  const c2 = row("sk_3", "skill_cite", "u_sofia", 2, CITE, ago(3));
  for (const r of [c1, c2]) { r.results = passAll(CITE); r.runs = 2; r.signers.push(signer(r, "author", "u_sofia", sofia)); countersign(r); }
  c1.published = ago(19); c1.installs = 3; c2.published = ago(2);
  const places: Place[] = [{ kind: "group", id: "g_bayes", name: "Bayesian Methods Reading Group" }, { kind: "agent", id: "u_ada_ai", name: "Ada's assistant (AI)" }];
  return { rows: [plot, c1, c2] as Row[], keys: [] as MemberKey[], places, puts: [{ id: "in_1", skill: "skill_cite", version: "sk_2", place: places[0]!, at: ago(10) }] as Put[], expert: true, n: 10 };
}
let st: ReturnType<typeof seed> | null = null;
const s = () => (st ??= seed());
export function resetSignedSkills(): void { st = null; }
/** Tests: change who the member is, or look at the stored rows. */
export function mockSignedSkills(change: Partial<{ expert: boolean; places: Place[] }> = {}): { rows: Row[]; puts: Put[] } { Object.assign(s(), change); return s(); }

const newest = (skill: string) => s().rows.filter((r) => r.skill === skill && r.status === "published").sort((a, b) => b.version - a.version)[0];
const current = () => s().keys.find((k) => !k.retired_at);
function blockers(r: Row) {
  if (r.status !== "draft") return [];
  return [...(r.scan.clean ? [] : [{ code: "scan", text: "The automatic check found wording that has to change first." }]),
    ...(r.results?.complete && r.results.passed === r.results.total ? [] : [{ code: "tests", text: "Its tests have not all passed yet." }]),
    ...(r.signers.some((x) => x.kind === "author") ? [] : [{ code: "sign", text: "It still needs your signature." }])];
}
function summary(r: Row, me: string) {
  return { version_id: r.id, skill_id: r.skill, name: r.content.name, version: r.version, description: r.content.description, changes: r.content.changes, status: r.status, sha256: r.sha,
    author: { id: r.author, name: NAMES[r.author] ?? "A member" }, mine: r.author === me, created_at: r.created, published_at: r.published, scan: r.scan,
    tests: { passed: r.results?.passed ?? null, total: (r.content.tests as unknown[]).length, complete: r.results?.complete ?? false, runs: r.runs },
    signers: r.signers, endorsements: r.signers.filter((x) => x.kind === "endorse").length, installs: r.installs, withdrawn: r.gone };
}
function full(r: Row, me: string): SkillVersion {
  const mine = r.author === me, readable = mine || r.status === "published";
  const status = r.status === "published" ? "ok" : r.status === "revoked" ? "withdrawn" : "draft";
  return { ...summary(r, me), content: readable ? r.content : null, test_results: readable ? r.results : null, recheck_results: null, sign_statement: statement(r, mine ? "author" : "endorse", me),
    blockers: mine ? blockers(r) : [], endorsed_by_me: r.signers.some((x) => x.kind === "endorse" && x.signer_id === me), latest_version_id: newest(r.skill)?.id ?? null,
    versions: s().rows.filter((x) => x.skill === r.skill && (mine || x.published)).sort((a, b) => b.version - a.version).map((x) => ({ version_id: x.id, version: x.version, status: x.status, published_at: x.published, changes: x.content.changes })),
    verification: { ok: status === "ok", status, why: status === "ok" ? "" : status === "draft" ? "This version is not published." : "This version was withdrawn." } } as SkillVersion;
}
function install(p: Put): Install {
  const r = s().rows.find((x) => x.id === p.version)!, n = newest(p.skill);
  return { install_id: p.id, skill_id: p.skill, version_id: r.id, name: String(r.content.name), version: r.version, status: r.status === "published" ? "ok" : "withdrawn", why: r.status === "published" ? "" : "This version was withdrawn.",
    update: n && n.id !== r.id ? { version_id: n.id, version: n.version, changes: String(n.content.changes) } : null, target: p.place, can_manage: true, installed_at: p.at };
}
function put(r: Row, place: Place): Res {
  const have = s().puts.find((p) => p.skill === r.skill && p.place.id === place.id);
  if (have) have.version = r.id;
  else s().puts.push({ id: `in_${++s().n}`, skill: r.skill, version: r.id, place, at: new Date().toISOString() });
  return ok({ install_id: (have ?? s().puts.at(-1)!).id, version_id: r.id, granted_scopes: [] });
}
function sign(r: Row, me: string, kind: "author" | "endorse", signature: string): Res | null {
  const k = current();
  if (!k) return err(400, "Set up your signing key first.");
  const fits = verify(k.public_key, signature, statementMessage(statement(r, kind, me)));
  if (!fits) return err(400, "The signature does not match your current key and this exact version.");
  r.signers.push({ signer_id: me, kind, name: NAMES[me] ?? "You", public_key: k.public_key, key_id: k.key_id, signed_at: new Date().toISOString(), signature, statement: { ...statement(r, kind, me) }, valid: true });
  return null;
}

function keys(method: string, path: string, b: Obj, me: string): Res {
  if (method === "GET" && path === "/signedskills/keys/me") {
    const k = current();
    return ok({ user_id: me, public_key: k?.public_key ?? null, key_id: k?.key_id ?? null, history: s().keys, expert: { papers: s().expert ? 3 : 0, badges: [], verified: s().expert } });
  }
  if (method === "PUT" && path === "/signedskills/keys/me") {
    const p = String(b.public_key);
    if (!verify(p, String(b.proof), keyProofMessage(me, p))) return err(400, "The key could not be checked: it was not signed by the key itself.");
    const old = current();
    if (old?.public_key === p) return ok({ ...old, replaced: false });
    if (s().keys.some((k) => k.public_key === p)) return err(409, "That key was used before. Make a new one.");
    if (old) { old.retired_at = new Date().toISOString(); old.retired_reason = "replaced"; }
    const k: MemberKey = { key_id: keyId(p), public_key: p, created_at: new Date().toISOString(), retired_at: null, retired_reason: "" };
    s().keys.unshift(k);
    return ok({ ...k, replaced: !!old });
  }
  if (method === "POST" && path === "/signedskills/keys/me/retire") {
    const k = b.key_id ? s().keys.find((x) => x.key_id === b.key_id) : current();
    if (!k) return err(404, "you have no signing key in use");
    k.retired_at ??= new Date().toISOString();
    k.retired_reason = b.compromised ? "compromised" : "stopped";
    let withdrawn = 0;
    if (b.compromised) for (const r of s().rows) if (r.status === "published" && r.signers.some((x) => x.kind === "author" && x.public_key === k.public_key)) {
      r.status = "revoked"; r.gone = { why: "Withdrawn because its author's signing key was stolen.", reason: "", at: new Date().toISOString() }; withdrawn++;
    }
    return ok({ key: k, withdrawn });
  }
  return { hit: false };
}

function version(method: string, id: string, what: string | undefined, b: Obj, me: string): Res {
  const r = s().rows.find((x) => x.id === id);
  if (!r || (r.author !== me && !r.published)) return err(404, "version not found");
  if (!what) {
    if (method === "GET") return ok(full(r, me));
    if (r.published) return err(409, "This version is public and cannot be changed. Make a new version.");
    if (method === "PUT") { Object.assign(r, row(r.id, r.skill, me, r.version, b as unknown as SkillDraft, r.created)); return ok(full(r, me)); }
    if (method === "DELETE") { s().rows = s().rows.filter((x) => x !== r); return ok(); }
  }
  if (what === "test") {
    const d = r.content as unknown as SkillDraft;
    const done = r.results && !r.results.complete ? r.results.cases : [];
    const cases = [...done, ...passAll(d).cases.slice(done.length, done.length + 2)].map((c, i) => (d.tests[i]!.input.includes("fail") ? { ...c, passed: false, failures: ["missing: a word"] } : c));
    const complete = cases.length === d.tests.length;
    r.results = { cases, passed: cases.filter((c) => c.passed).length, total: d.tests.length, complete };
    if (complete) r.runs++;
    if (!blockers(r).length && r.status === "draft") countersign(r);
    return ok(full(r, me));
  }
  if (what === "sign") { const e = sign(r, me, "author", String(b.signature)); if (e) return e; if (!blockers(r).length) countersign(r); return ok(full(r, me)); }
  if (what === "publish") return blockers(r).length ? err(409, blockers(r)[0]!.text) : ok(full(r, me));
  if (what === "endorse" && method === "POST") return sign(r, me, "endorse", String(b.signature)) ?? ok(full(r, me));
  if (what === "endorse") { r.signers = r.signers.filter((x) => !(x.kind === "endorse" && x.signer_id === me)); return ok(); }
  if (what === "revoke") { r.status = "revoked"; r.gone = { why: r.author === me ? "Withdrawn by its author." : "Withdrawn by Agora staff.", reason: String(b.reason ?? ""), at: new Date().toISOString() }; return ok(summary(r, me)); }
  if (what === "install") return put(r, s().places.find((p) => p.id === b.target_id) ?? s().places[0]!);
  return { hit: false };
}

export function signedskillsMock(method: string, path: string, body: unknown, me: string, query: Obj = {}): Res {
  if (!path.startsWith("/signedskills/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  if (path.startsWith("/signedskills/keys/")) return keys(method, path, b, me);
  const m = /^\/signedskills\/versions\/([^/]+)(?:\/(\w+))?$/.exec(path);
  if (m) return version(method, decodeURIComponent(m[1]!), m[2], b, me);
  const i = /^\/signedskills\/installs\/([^/]+)(\/update)?$/.exec(path);
  if (i) {
    const p = s().puts.find((x) => x.id === i[1]);
    if (!p) return err(404, "not found");
    if (method === "DELETE") { s().puts = s().puts.filter((x) => x !== p); return ok(); }
    return put(newest(p.skill)!, p.place);
  }
  if (method === "POST" && path === "/signedskills/skills") {
    const skill = (b.skill_id as string) || `skill_${++s().n}`;
    const { skill_id: _drop, ...d } = b;
    void _drop;
    const n = Math.max(0, ...s().rows.filter((r) => r.skill === skill).map((r) => r.version)) + 1;
    const r = row(`sk_${++s().n}`, skill, me, n, d as unknown as SkillDraft, new Date().toISOString());
    s().rows.push(r);
    return ok(full(r, me));
  }
  switch (path) {
    case "/signedskills/skills": {
      const words = String(query.q ?? "").toLowerCase().split(/\s+/).filter(Boolean);
      return ok(Number(query.offset ?? 0) ? [] : s().rows.filter((r) => newest(r.skill) === r && words.every((w) => `${r.content.name} ${r.content.description}`.toLowerCase().includes(w))).map((r) => summary(r, me)));
    }
    case "/signedskills/skills/mine": return ok(s().rows.filter((r) => r.author === me).reverse().map((r) => summary(r, me)));
    case "/signedskills/targets": return ok(s().places);
    case "/signedskills/installs": return ok(s().puts.map(install));
    case "/signedskills/agora-key": return ok({ public_key: pub(AGORA), key_id: keyId(pub(AGORA)), ready: true, trusted: [{ key_id: keyId(pub(AGORA)), public_key: pub(AGORA), current: true }] });
    case "/signedskills/revocations/signed": {
      const entries = s().rows.filter((r) => r.gone).map((r) => ({ version_id: r.id, sha256: r.sha, code: "author", revoked_at: r.gone!.at }));
      const list = { format: "agora-skill-revocations", version: 2, issued_at: new Date().toISOString(), count: entries.length, entries, key_id: keyId(pub(AGORA)) };
      return ok({ list, signature: b64(ed25519.sign(revocationsMessage(list), AGORA)), public_key: pub(AGORA) });
    }
  }
  return { hit: false };
}
